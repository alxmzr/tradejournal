"""
Trading OS - Smart Trade Parser
Parses trade strings from MT4/MT5, TradingView, IB, and free-form text.

Supported formats:
  [1] Free-form:  EURUSD buy 1.0850 SL 1.0800 TP 1.0950 lot 0.1
  [2] MT4/MT5:    2024.01.15 14:30 EURUSD buy 0.10 1.0850 sl: 1.0800 tp: 1.0950
  [3] TradingView: Long BTCUSD @ 42000 | Stop 41000 | Target 44000 | 0.5
  [4] Short-form: sell GOLD 1920 1900 1960 0.2
  [5] Telegram:   /trade EURUSD B 1.0850 SL1.0800 TP1.0950 0.1
"""

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional
import logging

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Symbol normalization map
# ---------------------------------------------------------------------------
SYMBOL_ALIASES = {
    "EUR/USD": "EURUSD", "GBP/USD": "GBPUSD", "USD/JPY": "USDJPY",
    "USD/CHF": "USDCHF", "AUD/USD": "AUDUSD", "NZD/USD": "NZDUSD",
    "USD/CAD": "USDCAD", "EUR/GBP": "EURGBP", "EUR/JPY": "EURJPY",
    "GBP/JPY": "GBPJPY", "XAU/USD": "XAUUSD", "GOLD": "XAUUSD",
    "SILVER": "XAGUSD", "OIL": "USOIL", "BTC": "BTCUSD",
    "ETH": "ETHUSD", "SP500": "SPX500", "NAS100": "NAS100",
    "DOW": "US30", "DAX": "GER40",
}

DIRECTION_ALIASES = {
    "b": "buy", "l": "buy", "long": "buy", "buy": "buy",
    "s": "sell", "short": "sell", "sell": "sell",
}

# Trading session hours (UTC)
SESSION_HOURS = {
    "Asia":    (0, 9),
    "Europe":  (7, 16),
    "America": (13, 22),
}


@dataclass
class ParsedTrade:
    symbol: str = ""
    direction: str = ""           # "buy" | "sell"
    entry_price: Optional[float] = None
    sl_price: Optional[float] = None
    tp_price: Optional[float] = None
    lot_size: Optional[float] = None
    open_time: Optional[datetime] = None
    close_time: Optional[datetime] = None
    exit_price: Optional[float] = None
    gross_pnl: Optional[float] = None
    commission: Optional[float] = None
    strategy_tag: Optional[str] = None
    comment: Optional[str] = None
    source: str = "manual"
    raw_input: str = ""
    parse_errors: list = field(default_factory=list)

    # --- Computed on post-process ---
    planned_rr: Optional[float] = None
    trading_session: Optional[str] = None
    day_of_week: Optional[str] = None
    hour_of_day: Optional[int] = None

    @property
    def is_valid(self) -> bool:
        return bool(self.symbol and self.direction and self.entry_price)


class TradeParser:
    """
    Multi-format trade parser with fallback chain.
    Each strategy is tried in order; the first successful parse wins.
    """

    # -----------------------------------------------------------------------
    # Regex Patterns
    # -----------------------------------------------------------------------

    # Symbols: 2-10 uppercase chars, optionally with / separator
    RE_SYMBOL = r'\b([A-Z]{2,6}(?:[/_]?[A-Z]{2,4})?)\b'

    # Direction
    RE_DIR = r'\b(buy|sell|long|short|b|s|l)\b'

    # Price: decimal number
    RE_PRICE = r'(\d{1,6}(?:[.,]\d{1,6})?)'

    # Lot size: small decimal
    RE_LOT = r'(?:lot[s]?|size|qty|volume)[\s:=]*(\d+(?:[.,]\d{1,4})?)'

    # Stop Loss
    RE_SL = r'(?:sl|stop[_\s]?loss|stop)[\s:=@]*' + RE_PRICE

    # Take Profit
    RE_TP = r'(?:tp|take[_\s]?profit|target|tgt)[\s:=@]*' + RE_PRICE

    # MT4/MT5 datetime: 2024.01.15 14:30:00
    RE_MT_DT = r'(\d{4}[./]\d{2}[./]\d{2}\s+\d{2}:\d{2}(?::\d{2})?)'

    # ISO datetime
    RE_ISO_DT = r'(\d{4}-\d{2}-\d{2}[T\s]\d{2}:\d{2}(?::\d{2})?)'

    # PnL / Profit
    RE_PNL = r'(?:pnl|profit|p&l|result|р/л)[\s:=]*([+-]?\d+(?:[.,]\d{1,2})?)'

    # Commission
    RE_COMM = r'(?:comm(?:ission)?|fee)[\s:=]*([+-]?\d+(?:[.,]\d{1,4})?)'

    # Strategy tag
    RE_TAG = r'(#\w+)'

    def __init__(self):
        self._compile_patterns()

    def _compile_patterns(self):
        flags = re.IGNORECASE | re.UNICODE
        self.p_symbol = re.compile(self.RE_SYMBOL, flags)
        self.p_dir = re.compile(self.RE_DIR, flags)
        self.p_lot = re.compile(self.RE_LOT, flags)
        self.p_sl = re.compile(self.RE_SL, flags)
        self.p_tp = re.compile(self.RE_TP, flags)
        self.p_dt_mt = re.compile(self.RE_MT_DT)
        self.p_dt_iso = re.compile(self.RE_ISO_DT)
        self.p_pnl = re.compile(self.RE_PNL, flags)
        self.p_comm = re.compile(self.RE_COMM, flags)
        self.p_tag = re.compile(self.RE_TAG)

    # -----------------------------------------------------------------------
    # Public API
    # -----------------------------------------------------------------------

    def parse(self, text: str, source: str = "manual") -> ParsedTrade:
        """Main entry point. Returns a ParsedTrade dataclass."""
        trade = ParsedTrade(raw_input=text, source=source)
        text_clean = text.strip()

        # Try specialized parsers first, then fall back to universal
        parsers = [
            self._try_mt4_format,
            self._try_tradingview_format,
            self._try_telegram_format,
            self._try_universal_format,
        ]

        for parser_fn in parsers:
            try:
                result = parser_fn(text_clean, trade)
                if result and result.is_valid:
                    self._post_process(result)
                    return result
            except Exception as e:
                logger.debug(f"Parser {parser_fn.__name__} failed: {e}")

        # If all parsers failed, return whatever partial data we got
        trade.parse_errors.append("Could not fully parse trade. Please check format.")
        self._post_process(trade)
        return trade

    # -----------------------------------------------------------------------
    # Format-specific parsers
    # -----------------------------------------------------------------------

    def _try_mt4_format(self, text: str, trade: ParsedTrade) -> Optional[ParsedTrade]:
        """
        MT4/MT5 history export format:
        2024.01.15 14:30 EURUSD buy 0.10 1.08500 0.00 1.0800 1.0950
        Or with labels:
        2024.01.15 14:30 | EURUSD | buy | lot: 0.10 | open: 1.0850 | sl: 1.0800 | tp: 1.0950
        """
        dt_match = self.p_dt_mt.search(text)
        if not dt_match:
            return None

        t = ParsedTrade(raw_input=text, source=trade.source)
        t.open_time = self._parse_dt(dt_match.group(1))

        remaining = text[dt_match.end():].strip()

        # MT4 positional: SYMBOL DIR LOT ENTRY [sl:X] [tp:X]
        mt4_pos = re.match(
            r'([A-Z]{3,10}(?:[/_][A-Z]{2,4})?)\s+(buy|sell)\s+'
            r'(\d+(?:[.,]\d+)?)\s+(\d+(?:[.,]\d+)?)',
            remaining, re.IGNORECASE
        )
        if mt4_pos:
            t.symbol = self._normalize_symbol(mt4_pos.group(1))
            t.direction = mt4_pos.group(2).lower()
            n1 = self._to_float(mt4_pos.group(3))
            n2 = self._to_float(mt4_pos.group(4))
            # Heuristic: lot < 100; entry is larger or has more decimals
            if n1 < 100 and n2 > 100:
                t.lot_size, t.entry_price = n1, n2
            elif n1 > 100:
                t.entry_price = n1
                t.lot_size = n2 if n2 < 100 else None
            else:
                s1, s2 = mt4_pos.group(3), mt4_pos.group(4)
                dec1 = len(s1.split('.')[-1]) if '.' in s1 else 0
                dec2 = len(s2.split('.')[-1]) if '.' in s2 else 0
                if dec2 >= dec1:
                    t.lot_size, t.entry_price = n1, n2
                else:
                    t.entry_price, t.lot_size = n1, n2

        self._extract_sl_tp_lot(remaining, t)
        if not t.is_valid:
            self._extract_common_fields(remaining, t)

        if not t.is_valid:
            return None

        return t

    def _try_tradingview_format(self, text: str, trade: ParsedTrade) -> Optional[ParsedTrade]:
        """
        TradingView alert format:
        Long BTCUSD @ 42000 | Stop 41000 | Target 44000 | Size 0.5
        Short EURUSD entry: 1.0850, stop: 1.0800, target: 1.0950
        """
        # Must have @ or entry: keyword
        if not re.search(r'[@]|entry[\s:]+', text, re.IGNORECASE):
            return None

        t = ParsedTrade(raw_input=text, source=trade.source)

        # Direction + symbol at start
        m = re.match(
            r'^\s*(long|short|buy|sell)\s+([A-Z]{2,10}(?:[/_][A-Z]{2,4})?)\s*[@]?\s*' + self.RE_PRICE,
            text, re.IGNORECASE
        )
        if m:
            t.direction = DIRECTION_ALIASES.get(m.group(1).lower(), m.group(1).lower())
            t.symbol = self._normalize_symbol(m.group(2))
            t.entry_price = self._to_float(m.group(3))

        self._extract_sl_tp_lot(text, t)
        return t if t.is_valid else None

    def _try_telegram_format(self, text: str, trade: ParsedTrade) -> Optional[ParsedTrade]:
        """
        Telegram bot shorthand:
        /trade EURUSD B 1.0850 SL1.0800 TP1.0950 0.1
        EURUSD buy 1.0850/1.0800/1.0950 0.1    (entry/SL/TP)
        """
        t = ParsedTrade(raw_input=text, source="telegram")

        # Pattern: SYMBOL DIR ENTRY [SL] [TP] [LOT]
        m = re.match(
            r'(?:/trade\s+)?'
            r'([A-Z]{2,10}(?:[/_][A-Z]{2,4})?)\s+'  # symbol
            r'(buy|sell|b|s|long|short|l)\s+'         # direction
            r'(\d+[.,]\d+)'                            # entry
            r'(?:[/\s]+(\d+[.,]\d+))?'                # optional SL
            r'(?:[/\s]+(\d+[.,]\d+))?'                # optional TP
            r'(?:\s+(\d+[.,]\d+))?',                  # optional lot
            text, re.IGNORECASE
        )
        if not m:
            return None

        t.symbol = self._normalize_symbol(m.group(1))
        t.direction = DIRECTION_ALIASES.get(m.group(2).lower(), m.group(2).lower())
        t.entry_price = self._to_float(m.group(3))
        if m.group(4): t.sl_price = self._to_float(m.group(4))
        if m.group(5): t.tp_price = self._to_float(m.group(5))
        if m.group(6): t.lot_size = self._to_float(m.group(6))

        # Also try SL/TP with labels in case they were added after
        self._extract_sl_tp_lot(text, t)

        return t if t.is_valid else None

    def _try_universal_format(self, text: str, trade: ParsedTrade) -> Optional[ParsedTrade]:
        """
        Catch-all universal parser. Works on any order of tokens.
        """
        t = ParsedTrade(raw_input=text, source=trade.source)
        self._extract_common_fields(text, t)
        return t if t.is_valid else None

    # -----------------------------------------------------------------------
    # Field extraction helpers
    # -----------------------------------------------------------------------

    def _extract_common_fields(self, text: str, t: ParsedTrade):
        """Extract all fields from text using patterns."""
        # Symbol — first check aliases map directly (handles GOLD, BTC, etc.)
        if not t.symbol:
            text_upper = text.upper()
            for alias, canonical in SYMBOL_ALIASES.items():
                # normalize alias for word boundary search
                alias_clean = alias.replace("/", "").replace("_", "")
                if re.search(r'\b' + re.escape(alias_clean) + r'\b', text_upper):
                    t.symbol = canonical
                    break

        if not t.symbol:
            for m in self.p_symbol.finditer(text):
                candidate = self._normalize_symbol(m.group(1))
                if self._is_likely_symbol(candidate):
                    t.symbol = candidate
                    break

        # Direction
        if not t.direction:
            m = self.p_dir.search(text)
            if m:
                t.direction = DIRECTION_ALIASES.get(m.group(1).lower(), m.group(1).lower())

        # Entry price (first price after direction keyword)
        if not t.entry_price:
            dir_match = self.p_dir.search(text)
            search_text = text[dir_match.end():] if dir_match else text
            # Match decimals first, then integers >= 10 (to avoid lot confusion)
            prices = re.findall(r'\b(\d{1,6}[.,]\d{2,6})\b', search_text)
            if not prices:
                prices = re.findall(r'\b(\d{3,7})\b', search_text)
            if prices:
                t.entry_price = self._to_float(prices[0])

        # SL / TP / Lot
        self._extract_sl_tp_lot(text, t)

        # PnL
        pnl_m = self.p_pnl.search(text)
        if pnl_m:
            t.gross_pnl = self._to_float(pnl_m.group(1))

        # Commission
        comm_m = self.p_comm.search(text)
        if comm_m:
            t.commission = self._to_float(comm_m.group(1))

        # Tags
        tags = self.p_tag.findall(text)
        if tags:
            t.strategy_tag = " ".join(tags)

        # Datetime
        if not t.open_time:
            for p in [self.p_dt_iso, self.p_dt_mt]:
                m = p.search(text)
                if m:
                    t.open_time = self._parse_dt(m.group(1))
                    break

    def _extract_sl_tp_lot(self, text: str, t: ParsedTrade):
        """Extract SL, TP, and lot from labeled fields."""
        if not t.sl_price:
            m = self.p_sl.search(text)
            if m:
                t.sl_price = self._to_float(m.group(1))

        if not t.tp_price:
            m = self.p_tp.search(text)
            if m:
                t.tp_price = self._to_float(m.group(1))

        if not t.lot_size:
            m = self.p_lot.search(text)
            if m:
                t.lot_size = self._to_float(m.group(1))
            else:
                # Fallback: last standalone small decimal (e.g. "0.1" or "1.0")
                lots = re.findall(r'\b(0\.\d{1,4}|[1-9]\d?(?:\.\d{1,2})?)\b', text)
                if lots:
                    t.lot_size = self._to_float(lots[-1])

    # -----------------------------------------------------------------------
    # Post-processing: compute derived fields
    # -----------------------------------------------------------------------

    def _post_process(self, t: ParsedTrade):
        """Compute R:R, session, day, hour from raw fields."""
        # Planned R:R
        if t.entry_price and t.sl_price and t.tp_price:
            risk = abs(t.entry_price - t.sl_price)
            reward = abs(t.tp_price - t.entry_price)
            if risk > 0:
                t.planned_rr = round(reward / risk, 2)

        # Trading session & time fields
        if not t.open_time:
            t.open_time = datetime.utcnow()

        t.day_of_week = t.open_time.strftime("%A")
        t.hour_of_day = t.open_time.hour
        t.trading_session = self._get_session(t.open_time.hour)

    # -----------------------------------------------------------------------
    # Utility methods
    # -----------------------------------------------------------------------

    @staticmethod
    def _normalize_symbol(raw: str) -> str:
        upper = raw.upper().replace("/", "").replace("_", "")
        return SYMBOL_ALIASES.get(raw.upper(), upper)

    @staticmethod
    def _is_likely_symbol(s: str) -> bool:
        """Heuristic: symbols are 4-10 chars, known patterns."""
        if len(s) < 3 or len(s) > 12:
            return False
        # Skip common English words that match the regex
        skip = {"AND", "THE", "FOR", "BUY", "SELL", "LONG", "SHORT",
                 "LOT", "SL", "TP", "PNL", "ENTRY", "STOP", "SIZE"}
        return s not in skip

    @staticmethod
    def _to_float(s: str) -> float:
        return float(str(s).replace(",", "."))

    @staticmethod
    def _parse_dt(s: str) -> Optional[datetime]:
        formats = [
            "%Y.%m.%d %H:%M:%S",
            "%Y.%m.%d %H:%M",
            "%Y/%m/%d %H:%M:%S",
            "%Y/%m/%d %H:%M",
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d %H:%M",
        ]
        for fmt in formats:
            try:
                return datetime.strptime(s.strip(), fmt)
            except ValueError:
                continue
        return None

    @staticmethod
    def _get_session(hour: int) -> str:
        if 0 <= hour < 7:
            return "Asia"
        elif 7 <= hour < 9:
            return "Overlap"   # Asia/Europe overlap
        elif 9 <= hour < 13:
            return "Europe"
        elif 13 <= hour < 16:
            return "Overlap"   # Europe/America overlap
        elif 16 <= hour < 22:
            return "America"
        else:
            return "Off-hours"
