"""Account settings — cash balance and strategy defaults.

Single-row table. GET returns it (creating defaults on first call); PUT updates it.
The CSP scanner reads cash_balance as its default investment size, and the
Positions tab shows cash + capital tied up so you can see free buying power.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.db.models import AccountSettings

router = APIRouter(prefix="/api/settings", tags=["settings"])


class SettingsIn(BaseModel):
    cash_balance: Optional[float] = None
    default_discount_pct: Optional[float] = None
    default_stop_loss_pct: Optional[float] = None


def _get_or_create(db: Session) -> AccountSettings:
    row = db.get(AccountSettings, 1)
    if row is None:
        row = AccountSettings(id=1)
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


@router.get("/")
def get_settings(db: Session = Depends(get_db)):
    return _get_or_create(db).to_dict()


@router.put("/")
def update_settings(body: SettingsIn, db: Session = Depends(get_db)):
    row = _get_or_create(db)
    if body.cash_balance is not None:
        row.cash_balance = body.cash_balance
    if body.default_discount_pct is not None:
        row.default_discount_pct = body.default_discount_pct
    if body.default_stop_loss_pct is not None:
        row.default_stop_loss_pct = body.default_stop_loss_pct
    row.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(row)
    return row.to_dict()
