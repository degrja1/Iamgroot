"""SQLAlchemy ORM models."""
from __future__ import annotations

from datetime import datetime, date
from typing import Optional

from sqlalchemy import String, Float, Integer, DateTime, Date, Boolean, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class Position(Base):
    """An open wheel-strategy position.

    Covers three legs:
      - 'cash_secured_put': premium-collecting put, awaiting potential assignment
      - 'covered_call':     short call against shares we own
      - 'shares':           assigned stock awaiting CC sale or sale on close
    """

    __tablename__ = "positions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    leg: Mapped[str] = mapped_column(String(32))  # cash_secured_put | covered_call | shares
    symbol: Mapped[str] = mapped_column(String(16), index=True)
    quantity: Mapped[int] = mapped_column(Integer)  # contracts (options) or shares
    strike: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    expiration: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    premium: Mapped[Optional[float]] = mapped_column(Float, nullable=True)  # per share
    cost_basis: Mapped[Optional[float]] = mapped_column(Float, nullable=True)  # per share (for shares leg)
    opened_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "leg": self.leg,
            "symbol": self.symbol,
            "quantity": self.quantity,
            "strike": self.strike,
            "expiration": self.expiration.isoformat() if self.expiration else None,
            "premium": self.premium,
            "cost_basis": self.cost_basis,
            "opened_at": self.opened_at.isoformat() if self.opened_at else None,
            "closed_at": self.closed_at.isoformat() if self.closed_at else None,
            "notes": self.notes,
        }


class AccountSettings(Base):
    """Single-row table holding account-level inputs the strategy pages read from.

    Kept as a table (not .env) because the user edits these from the UI and they
    change often. When the Tastytrade adapter lands, `cash_balance` can be
    refreshed straight from the broker instead of typed by hand.
    """

    __tablename__ = "account_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    cash_balance: Mapped[float] = mapped_column(Float, default=10000.0)
    default_discount_pct: Mapped[float] = mapped_column(Float, default=0.08)
    default_stop_loss_pct: Mapped[float] = mapped_column(Float, default=0.04)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "cash_balance": self.cash_balance,
            "default_discount_pct": self.default_discount_pct,
            "default_stop_loss_pct": self.default_stop_loss_pct,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class WatchlistItem(Base):
    """A ticker the user is hunting on, with optional alert thresholds."""

    __tablename__ = "watchlist"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    target_discount_pct: Mapped[float] = mapped_column(Float, default=0.08)  # for CSP strike picking
    iv_rank_min: Mapped[Optional[float]] = mapped_column(Float, nullable=True)  # alert if IV rank > this
    price_below: Mapped[Optional[float]] = mapped_column(Float, nullable=True)  # alert if price drops below
    price_above: Mapped[Optional[float]] = mapped_column(Float, nullable=True)  # alert if price rises above
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    added_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "symbol": self.symbol,
            "target_discount_pct": self.target_discount_pct,
            "iv_rank_min": self.iv_rank_min,
            "price_below": self.price_below,
            "price_above": self.price_above,
            "enabled": self.enabled,
            "added_at": self.added_at.isoformat() if self.added_at else None,
            "notes": self.notes,
        }
