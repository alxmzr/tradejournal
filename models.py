"""
Trading OS - Database Models
SQLAlchemy models for SQLite storage
"""

from sqlalchemy import (
    create_engine, Column, Integer, Float, String,
    DateTime, Text, Enum, Boolean, ForeignKey
)
from sqlalchemy.orm import declarative_base, relationship, sessionmaker
from datetime import datetime
import enum

Base = declarative_base()


class Direction(str, enum.Enum):
    BUY = "buy"
    SELL = "sell"


class TradeStatus(str, enum.Enum):
    OPEN = "open"
    CLOSED = "closed"
    CANCELLED = "cancelled"


class Session(str, enum.Enum):
    ASIA = "Asia"
    EUROPE = "Europe"
    AMERICA = "America"
    OVERLAP = "Overlap"
    OFF = "Off-hours"


class Trade(Base):
    __tablename__ = "trades"

    id = Column(Integer, primary_key=True, autoincrement=True)

    # --- Core Fields ---
    symbol = Column(String(20), nullable=False, index=True)
    direction = Column(Enum(Direction), nullable=False)
    status = Column(Enum(TradeStatus), default=TradeStatus.CLOSED)

    # --- Price Data ---
    entry_price = Column(Float, nullable=False)
    exit_price = Column(Float, nullable=True)
    sl_price = Column(Float, nullable=True)
    tp_price = Column(Float, nullable=True)
    lot_size = Column(Float, nullable=False, default=0.01)

    # --- Time ---
    open_time = Column(DateTime, nullable=False, default=datetime.utcnow)
    close_time = Column(DateTime, nullable=True)

    # --- P&L ---
    gross_pnl = Column(Float, nullable=True)        # Before costs
    commission = Column(Float, default=0.0)
    slippage = Column(Float, default=0.0)
    net_pnl = Column(Float, nullable=True)          # After costs
    pips = Column(Float, nullable=True)

    # --- Risk Metrics ---
    risk_reward = Column(Float, nullable=True)       # Actual R:R
    planned_rr = Column(Float, nullable=True)        # Planned R:R from SL/TP
    risk_percent = Column(Float, nullable=True)      # % of deposit risked
    deposit_at_open = Column(Float, nullable=True)   # Deposit snapshot

    # --- Classification ---
    trading_session = Column(Enum(Session), nullable=True)
    day_of_week = Column(String(10), nullable=True)  # Monday, Tuesday...
    hour_of_day = Column(Integer, nullable=True)     # 0-23

    # --- Tags & Notes ---
    strategy_tag = Column(String(100), nullable=True)  # e.g. #Rebound
    comment = Column(Text, nullable=True)
    screenshot_url = Column(String(500), nullable=True)

    # --- Source ---
    source = Column(String(50), default="manual")   # manual / telegram / mt4 / csv

    # --- Timestamps ---
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # --- AI Analysis ---
    ai_feedback = Column(Text, nullable=True)
    ai_risk_flags = Column(Text, nullable=True)     # JSON string of warnings

    def __repr__(self):
        return f"<Trade #{self.id} {self.symbol} {self.direction} @ {self.entry_price}>"

    def to_dict(self):
        return {
            "id": self.id,
            "symbol": self.symbol,
            "direction": self.direction.value if self.direction else None,
            "status": self.status.value if self.status else None,
            "entry_price": self.entry_price,
            "exit_price": self.exit_price,
            "sl_price": self.sl_price,
            "tp_price": self.tp_price,
            "lot_size": self.lot_size,
            "open_time": self.open_time.isoformat() if self.open_time else None,
            "close_time": self.close_time.isoformat() if self.close_time else None,
            "gross_pnl": self.gross_pnl,
            "commission": self.commission,
            "slippage": self.slippage,
            "net_pnl": self.net_pnl,
            "pips": self.pips,
            "risk_reward": self.risk_reward,
            "planned_rr": self.planned_rr,
            "risk_percent": self.risk_percent,
            "trading_session": self.trading_session.value if self.trading_session else None,
            "day_of_week": self.day_of_week,
            "hour_of_day": self.hour_of_day,
            "strategy_tag": self.strategy_tag,
            "comment": self.comment,
            "screenshot_url": self.screenshot_url,
            "source": self.source,
            "ai_feedback": self.ai_feedback,
            "ai_risk_flags": self.ai_risk_flags,
        }


class AccountSnapshot(Base):
    """Daily deposit snapshots for equity curve"""
    __tablename__ = "account_snapshots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    date = Column(DateTime, nullable=False, unique=True)
    balance = Column(Float, nullable=False)
    equity = Column(Float, nullable=True)
    drawdown = Column(Float, nullable=True)     # Max drawdown at this point
    created_at = Column(DateTime, default=datetime.utcnow)


def init_db(db_path: str = "trading_journal.db"):
    """Initialize the database and return engine + session factory"""
    engine = create_engine(f"sqlite:///{db_path}", echo=False)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    return engine, SessionLocal
