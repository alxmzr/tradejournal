"""
Trading OS — Chart Data Engine (Этап 4)
Получение OHLCV свечей для построения графиков сделок.

Уровни фолбека:
  1. yfinance   — бесплатно, без авторизации, покрывает форекс/крипто/акции
  2. tvdatafeed — если установлен и настроен (опционально)
  3. synthetic  — синтетические свечи из данных сделки (гарантированный фолбек)
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Optional, Tuple
import logging

logger = logging.getLogger(__name__)

# ── Символы: маппинг из нашего формата → yfinance тикеры ───────────────────
YF_SYMBOL_MAP = {
    # Forex (через Forex API yfinance)
    "EURUSD": "EURUSD=X",  "GBPUSD": "GBPUSD=X",  "USDJPY": "USDJPY=X",
    "USDCHF": "USDCHF=X",  "AUDUSD": "AUDUSD=X",  "NZDUSD": "NZDUSD=X",
    "USDCAD": "USDCAD=X",  "EURGBP": "EURGBP=X",  "EURJPY": "EURJPY=X",
    "GBPJPY": "GBPJPY=X",  "EURCHF": "EURCHF=X",  "AUDCAD": "AUDCAD=X",
    "CADJPY": "CADJPY=X",  "AUDNZD": "AUDNZD=X",  "NZDJPY": "NZDJPY=X",
    # Metals / Commodities
    "XAUUSD": "GC=F",      "XAGUSD": "SI=F",       "USOIL":  "CL=F",
    "UKOIL":  "BZ=F",      "NATGAS": "NG=F",
    # Crypto
    "BTCUSD": "BTC-USD",   "ETHUSD": "ETH-USD",    "BNBUSD": "BNB-USD",
    "SOLUSD": "SOL-USD",   "ADAUSD": "ADA-USD",    "XRPUSD": "XRP-USD",
    # Indices
    "SPX500": "^GSPC",     "NAS100": "^NDX",        "US30":   "^DJI",
    "GER40":  "^GDAXI",    "UK100":  "^FTSE",       "JPN225": "^N225",
}

# yfinance interval map: наш таймфрейм → yfinance interval + period
YF_INTERVALS = {
    "1m":  ("1m",  "7d"),
    "5m":  ("5m",  "60d"),
    "15m": ("15m", "60d"),
    "30m": ("30m", "60d"),
    "1h":  ("1h",  "730d"),
    "4h":  ("1h",  "730d"),   # yfinance нет 4h, используем 1h
    "1d":  ("1d",  "5y"),
    "1w":  ("1wk", "10y"),
}


class CandleData:
    """Результат загрузки свечей."""
    def __init__(self, df: pd.DataFrame, symbol: str, timeframe: str, source: str):
        self.df = df           # columns: time, open, high, low, close, volume
        self.symbol = symbol
        self.timeframe = timeframe
        self.source = source   # "yfinance" | "tvdatafeed" | "synthetic"

    @property
    def empty(self) -> bool:
        return self.df is None or len(self.df) == 0


class ChartDataEngine:
    """
    Загружает OHLCV данные из доступных источников.
    Использует кэш внутри сессии для избежания повторных запросов.
    """

    def __init__(self):
        self._cache: dict = {}

    # ── Public API ───────────────────────────────────────────────────────────

    def get_candles(
        self,
        symbol: str,
        timeframe: str = "1h",
        bars: int = 300,
        around_time: Optional[datetime] = None,
    ) -> CandleData:
        """
        Основной метод получения свечей.
        around_time — если указан, центрирует данные вокруг этого момента.
        """
        cache_key = f"{symbol}_{timeframe}_{bars}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        # Попытка 1: yfinance
        result = self._fetch_yfinance(symbol, timeframe, bars, around_time)
        if result and not result.empty:
            self._cache[cache_key] = result
            return result

        # Попытка 2: tvdatafeed (если установлен)
        result = self._fetch_tvdatafeed(symbol, timeframe, bars)
        if result and not result.empty:
            self._cache[cache_key] = result
            return result

        # Фолбек: синтетические свечи
        logger.warning(f"Не удалось загрузить данные для {symbol}, генерирую синтетические свечи")
        result = self._make_synthetic(symbol, timeframe, bars, around_time)
        self._cache[cache_key] = result
        return result

    def clear_cache(self):
        self._cache.clear()

    # ── yfinance ─────────────────────────────────────────────────────────────

    def _fetch_yfinance(
        self,
        symbol: str,
        timeframe: str,
        bars: int,
        around_time: Optional[datetime],
    ) -> Optional[CandleData]:
        try:
            import yfinance as yf
        except ImportError:
            logger.debug("yfinance не установлен")
            return None

        yf_ticker = YF_SYMBOL_MAP.get(symbol)
        if not yf_ticker:
            # Попробовать как есть (акции: AAPL, TSLA и т.д.)
            yf_ticker = symbol

        interval, period = YF_INTERVALS.get(timeframe, ("1h", "730d"))

        try:
            ticker = yf.Ticker(yf_ticker)

            if around_time:
                # Скачиваем диапазон ±N дней вокруг сделки
                days_back = self._bars_to_days(bars, timeframe)
                start = around_time - timedelta(days=days_back // 2)
                end   = around_time + timedelta(days=days_back // 2 + 2)
                # Не уходить в будущее
                end = min(end, datetime.utcnow() + timedelta(hours=1))
                df = ticker.history(start=start, end=end, interval=interval)
            else:
                df = ticker.history(period=period, interval=interval)

            if df.empty:
                return None

            df = df.reset_index()
            # Унифицируем колонки
            time_col = "Datetime" if "Datetime" in df.columns else "Date"
            df = df.rename(columns={
                time_col: "time",
                "Open": "open", "High": "high",
                "Low": "low", "Close": "close",
                "Volume": "volume",
            })
            df = df[["time", "open", "high", "low", "close", "volume"]].copy()
            df["time"] = pd.to_datetime(df["time"], utc=True).dt.tz_localize(None)
            df = df.sort_values("time").reset_index(drop=True)

            # Ограничиваем количество баров
            if len(df) > bars:
                df = df.tail(bars).reset_index(drop=True)

            logger.info(f"yfinance: загружено {len(df)} свечей для {symbol} ({timeframe})")
            return CandleData(df, symbol, timeframe, "yfinance")

        except Exception as e:
            logger.warning(f"yfinance ошибка для {symbol}: {e}")
            return None

    # ── tvdatafeed ────────────────────────────────────────────────────────────

    def _fetch_tvdatafeed(
        self,
        symbol: str,
        timeframe: str,
        bars: int,
    ) -> Optional[CandleData]:
        try:
            from tvDatafeed import TvDatafeed, Interval
        except ImportError:
            return None

        TV_INTERVALS = {
            "1m": Interval.in_1_minute,   "5m":  Interval.in_5_minute,
            "15m": Interval.in_15_minute, "30m": Interval.in_30_minute,
            "1h":  Interval.in_1_hour,    "4h":  Interval.in_4_hour,
            "1d":  Interval.in_daily,     "1w":  Interval.in_weekly,
        }

        # Определяем биржу по символу
        exchange_map = {
            "EURUSD": "FX_IDC", "GBPUSD": "FX_IDC", "USDJPY": "FX_IDC",
            "XAUUSD": "TVC",    "BTCUSD": "BINANCE", "ETHUSD": "BINANCE",
            "SPX500": "SP",     "NAS100": "NASDAQ",
        }
        exchange = exchange_map.get(symbol, "FX_IDC")
        interval = TV_INTERVALS.get(timeframe, Interval.in_1_hour)

        try:
            tv = TvDatafeed()  # без авторизации (guest mode)
            df = tv.get_hist(symbol=symbol, exchange=exchange,
                             interval=interval, n_bars=bars)
            if df is None or df.empty:
                return None

            df = df.reset_index()
            df = df.rename(columns={"datetime": "time"})
            df["time"] = pd.to_datetime(df["time"])
            df = df[["time", "open", "high", "low", "close", "volume"]].copy()
            df = df.sort_values("time").reset_index(drop=True)

            logger.info(f"tvdatafeed: загружено {len(df)} свечей для {symbol}")
            return CandleData(df, symbol, timeframe, "tvdatafeed")

        except Exception as e:
            logger.warning(f"tvdatafeed ошибка для {symbol}: {e}")
            return None

    # ── Synthetic fallback ────────────────────────────────────────────────────

    def _make_synthetic(
        self,
        symbol: str,
        timeframe: str,
        bars: int,
        around_time: Optional[datetime],
    ) -> CandleData:
        """
        Генерирует реалистичные синтетические OHLCV данные
        для демонстрации графика когда реальные данные недоступны.
        """
        rng = np.random.default_rng(hash(symbol) % (2**32))

        tf_minutes = {"1m": 1, "5m": 5, "15m": 15, "30m": 30,
                      "1h": 60, "4h": 240, "1d": 1440, "1w": 10080}
        minutes = tf_minutes.get(timeframe, 60)

        end_time = around_time or datetime.utcnow()
        start_time = end_time - timedelta(minutes=minutes * bars)

        times = pd.date_range(start=start_time, periods=bars, freq=f"{minutes}min")

        # Базовая цена по символу
        base_prices = {
            "EURUSD": 1.085, "GBPUSD": 1.265, "USDJPY": 149.5,
            "XAUUSD": 1950.0, "BTCUSD": 42000.0, "ETHUSD": 2200.0,
            "SPX500": 4800.0, "NAS100": 16500.0,
        }
        base = base_prices.get(symbol, 1.0)
        volatility = base * 0.0008  # ~0.08% per bar

        # Случайное блуждание
        returns = rng.normal(0, volatility, bars)
        closes = base * np.exp(np.cumsum(returns))

        highs  = closes * (1 + rng.uniform(0.0001, 0.003, bars))
        lows   = closes * (1 - rng.uniform(0.0001, 0.003, bars))
        opens  = np.roll(closes, 1)
        opens[0] = base

        df = pd.DataFrame({
            "time":   times,
            "open":   np.round(opens, 5),
            "high":   np.round(highs, 5),
            "low":    np.round(lows, 5),
            "close":  np.round(closes, 5),
            "volume": rng.integers(100, 5000, bars).astype(float),
        })

        return CandleData(df, symbol, timeframe, "synthetic")

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def _bars_to_days(bars: int, timeframe: str) -> int:
        tf_minutes = {"1m": 1, "5m": 5, "15m": 15, "30m": 30,
                      "1h": 60, "4h": 240, "1d": 1440, "1w": 10080}
        minutes = tf_minutes.get(timeframe, 60)
        total_minutes = bars * minutes
        # Учитываем что рынок ~12h/день активен (для форекс ~24h)
        return max(int(total_minutes / 60 / 16) + 1, 2)
