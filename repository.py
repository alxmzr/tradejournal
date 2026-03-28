"""
Trading OS - Trade Repository
All database operations: save, update, query trades.
"""

from datetime import datetime
from typing import List, Optional, Dict, Any
from sqlalchemy.orm import Session as DBSession
from sqlalchemy import func, extract

from models import Trade, AccountSnapshot, Direction, TradeStatus, init_db
from parser import TradeParser, ParsedTrade


class TradeRepository:

    def __init__(self, db_path: str = "trading_journal.db"):
        self.engine, self.SessionLocal = init_db(db_path)
        self.parser = TradeParser()

    def _session(self) -> DBSession:
        return self.SessionLocal()

    # -----------------------------------------------------------------------
    # Create
    # -----------------------------------------------------------------------

    def add_from_text(self, text: str, source: str = "manual",
                      deposit: Optional[float] = None) -> Dict[str, Any]:
        """Parse a text string and save the trade. Returns result dict."""
        parsed = self.parser.parse(text, source=source)

        if not parsed.is_valid:
            return {
                "success": False,
                "errors": parsed.parse_errors,
                "raw": text,
            }

        trade = self._parsed_to_model(parsed, deposit)
        with self._session() as db:
            db.add(trade)
            db.commit()
            db.refresh(trade)
            return {
                "success": True,
                "trade": trade.to_dict(),
                "planned_rr": parsed.planned_rr,
                "session": parsed.trading_session,
                "errors": parsed.parse_errors,
            }

    def add_trade(self, data: Dict[str, Any]) -> Trade:
        """Add a trade from a dict of fields (e.g. from web form)."""
        with self._session() as db:
            trade = Trade(**{k: v for k, v in data.items()
                             if hasattr(Trade, k)})
            self._compute_net_pnl(trade)
            db.add(trade)
            db.commit()
            db.refresh(trade)
            return trade

    # -----------------------------------------------------------------------
    # Read
    # -----------------------------------------------------------------------

    def get_all(self, limit: int = 500, offset: int = 0) -> List[Trade]:
        with self._session() as db:
            return db.query(Trade).order_by(Trade.open_time.desc()) \
                      .limit(limit).offset(offset).all()

    def get_by_id(self, trade_id: int) -> Optional[Trade]:
        with self._session() as db:
            return db.query(Trade).filter(Trade.id == trade_id).first()

    def get_by_symbol(self, symbol: str) -> List[Trade]:
        with self._session() as db:
            return db.query(Trade).filter(
                Trade.symbol == symbol.upper()
            ).order_by(Trade.open_time.desc()).all()

    def get_by_tag(self, tag: str) -> List[Trade]:
        with self._session() as db:
            return db.query(Trade).filter(
                Trade.strategy_tag.contains(tag)
            ).all()

    # -----------------------------------------------------------------------
    # Update
    # -----------------------------------------------------------------------

    def close_trade(self, trade_id: int, exit_price: float,
                    close_time: Optional[datetime] = None,
                    commission: float = 0.0,
                    slippage: float = 0.0) -> Optional[Trade]:
        """Close an open trade and compute P&L."""
        with self._session() as db:
            trade = db.query(Trade).filter(Trade.id == trade_id).first()
            if not trade:
                return None

            trade.exit_price = exit_price
            trade.close_time = close_time or datetime.utcnow()
            trade.commission = commission
            trade.slippage = slippage
            trade.status = TradeStatus.CLOSED

            # Compute gross P&L (simplified, for forex pips)
            if trade.direction == Direction.BUY:
                diff = exit_price - trade.entry_price
            else:
                diff = trade.entry_price - exit_price

            # Pips (assume 4-decimal pair: 1 pip = 0.0001)
            pip_size = self._get_pip_size(trade.symbol)
            trade.pips = round(diff / pip_size, 1)

            # Gross P&L (simplified: pips * lot * pip_value)
            pip_value = self._get_pip_value(trade.symbol, trade.lot_size)
            trade.gross_pnl = round(trade.pips * pip_value, 2)
            self._compute_net_pnl(trade)

            # Actual R:R
            if trade.sl_price:
                risk_pips = abs(trade.entry_price - trade.sl_price) / pip_size
                if risk_pips > 0:
                    trade.risk_reward = round(trade.pips / risk_pips, 2)

            db.commit()
            db.refresh(trade)
            return trade

    def update_ai_feedback(self, trade_id: int, feedback: str,
                           risk_flags: str = "") -> bool:
        with self._session() as db:
            trade = db.query(Trade).filter(Trade.id == trade_id).first()
            if not trade:
                return False
            trade.ai_feedback = feedback
            trade.ai_risk_flags = risk_flags
            db.commit()
            return True

    # -----------------------------------------------------------------------
    # Analytics queries
    # -----------------------------------------------------------------------

    def get_summary_stats(self) -> Dict[str, Any]:
        """Return key performance stats."""
        with self._session() as db:
            closed = db.query(Trade).filter(
                Trade.status == TradeStatus.CLOSED,
                Trade.net_pnl.isnot(None)
            ).all()

            if not closed:
                return {"total_trades": 0}

            total = len(closed)
            winners = [t for t in closed if (t.net_pnl or 0) > 0]
            losers  = [t for t in closed if (t.net_pnl or 0) < 0]

            win_rate = round(len(winners) / total * 100, 1)
            avg_win  = round(sum(t.net_pnl for t in winners) / len(winners), 2) if winners else 0
            avg_loss = round(sum(t.net_pnl for t in losers)  / len(losers),  2) if losers  else 0
            total_pnl = round(sum(t.net_pnl or 0 for t in closed), 2)

            gross_profit = sum(t.net_pnl for t in winners)
            gross_loss   = abs(sum(t.net_pnl for t in losers))
            profit_factor = round(gross_profit / gross_loss, 2) if gross_loss else float("inf")

            rr_list = [t.risk_reward for t in closed if t.risk_reward]
            avg_rr  = round(sum(rr_list) / len(rr_list), 2) if rr_list else None

            return {
                "total_trades":   total,
                "win_rate":       win_rate,
                "total_net_pnl":  total_pnl,
                "avg_win":        avg_win,
                "avg_loss":       avg_loss,
                "profit_factor":  profit_factor,
                "avg_rr":         avg_rr,
                "winners":        len(winners),
                "losers":         len(losers),
            }

    def get_pnl_by_symbol(self) -> List[Dict]:
        with self._session() as db:
            rows = db.query(
                Trade.symbol,
                func.count(Trade.id).label("count"),
                func.sum(Trade.net_pnl).label("total_pnl"),
                func.avg(Trade.net_pnl).label("avg_pnl"),
            ).filter(Trade.status == TradeStatus.CLOSED) \
             .group_by(Trade.symbol).all()
            return [{"symbol": r.symbol, "count": r.count,
                     "total_pnl": round(r.total_pnl or 0, 2),
                     "avg_pnl": round(r.avg_pnl or 0, 2)} for r in rows]

    def get_pnl_by_day(self) -> List[Dict]:
        with self._session() as db:
            rows = db.query(
                Trade.day_of_week,
                func.count(Trade.id).label("count"),
                func.sum(Trade.net_pnl).label("total_pnl"),
            ).filter(Trade.status == TradeStatus.CLOSED) \
             .group_by(Trade.day_of_week).all()
            return [{"day": r.day_of_week, "count": r.count,
                     "total_pnl": round(r.total_pnl or 0, 2)} for r in rows]

    def get_pnl_by_hour(self) -> List[Dict]:
        with self._session() as db:
            rows = db.query(
                Trade.hour_of_day,
                func.count(Trade.id).label("count"),
                func.sum(Trade.net_pnl).label("total_pnl"),
            ).filter(Trade.status == TradeStatus.CLOSED) \
             .group_by(Trade.hour_of_day) \
             .order_by(Trade.hour_of_day).all()
            return [{"hour": r.hour_of_day, "count": r.count,
                     "total_pnl": round(r.total_pnl or 0, 2)} for r in rows]

    def get_equity_curve(self) -> List[Dict]:
        """Returns sorted list of (date, cumulative_pnl) for equity curve."""
        with self._session() as db:
            trades = db.query(Trade).filter(
                Trade.status == TradeStatus.CLOSED,
                Trade.net_pnl.isnot(None),
                Trade.close_time.isnot(None),
            ).order_by(Trade.close_time).all()

            cumulative = 0.0
            result = []
            for t in trades:
                cumulative += t.net_pnl
                result.append({
                    "date": t.close_time.isoformat(),
                    "pnl": round(t.net_pnl, 2),
                    "cumulative": round(cumulative, 2),
                })
            return result

    # -----------------------------------------------------------------------
    # Helpers
    # -----------------------------------------------------------------------

    def _parsed_to_model(self, p: ParsedTrade,
                         deposit: Optional[float] = None) -> Trade:
        return Trade(
            symbol=p.symbol,
            direction=Direction(p.direction),
            entry_price=p.entry_price,
            exit_price=p.exit_price,
            sl_price=p.sl_price,
            tp_price=p.tp_price,
            lot_size=p.lot_size or 0.01,
            open_time=p.open_time or datetime.utcnow(),
            gross_pnl=p.gross_pnl,
            commission=p.commission or 0.0,
            net_pnl=None,  # computed on close
            planned_rr=p.planned_rr,
            trading_session=p.trading_session,
            day_of_week=p.day_of_week,
            hour_of_day=p.hour_of_day,
            strategy_tag=p.strategy_tag,
            comment=p.comment,
            deposit_at_open=deposit,
            source=p.source,
            status=TradeStatus.CLOSED if p.exit_price else TradeStatus.OPEN,
        )

    @staticmethod
    def _compute_net_pnl(trade: Trade):
        if trade.gross_pnl is not None:
            costs = (trade.commission or 0) + (trade.slippage or 0)
            trade.net_pnl = round(trade.gross_pnl - costs, 2)

    @staticmethod
    def _get_pip_size(symbol: str) -> float:
        """Return pip size for a given symbol."""
        jpy_pairs = ["USDJPY", "EURJPY", "GBPJPY", "CADJPY", "AUDJPY", "NZDJPY"]
        if symbol in jpy_pairs:
            return 0.01
        if symbol in ["XAUUSD", "GOLD"]:
            return 0.1
        if symbol in ["BTCUSD", "ETHUSD"]:
            return 1.0
        return 0.0001

    @staticmethod
    def _get_pip_value(symbol: str, lot_size: float) -> float:
        """Simplified pip value in USD."""
        # Standard lot = 100,000 units; 1 pip value ≈ $10 for most USD pairs
        if symbol in ["XAUUSD", "GOLD"]:
            return lot_size * 100  # Gold: 100 oz per lot
        if symbol in ["BTCUSD"]:
            return lot_size        # Crypto: 1 unit per lot typically
        return lot_size * 10       # Forex standard approximation
