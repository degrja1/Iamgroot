"""Open positions CRUD + live P&L."""
from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.analysis.greeks import black_scholes, time_to_expiry_years
from app.data.factory import get_provider
from app.db.database import get_db
from app.db.models import AccountSettings, Position

router = APIRouter(prefix="/api/positions", tags=["positions"])


class PositionIn(BaseModel):
    leg: str            # cash_secured_put | covered_call | shares
    symbol: str
    quantity: int
    strike: Optional[float] = None
    expiration: Optional[date] = None
    premium: Optional[float] = None
    cost_basis: Optional[float] = None
    notes: Optional[str] = None


@router.get("/")
def list_positions(include_live: bool = True, db: Session = Depends(get_db)):
    rows = db.query(Position).filter(Position.closed_at.is_(None)).order_by(Position.symbol).all()
    out: list[dict] = []
    provider = get_provider() if include_live else None
    for p in rows:
        d = p.to_dict()
        if include_live and provider:
            try:
                q = provider.quote(p.symbol)
                d["live_price"] = q.price
                if p.leg == "shares" and p.cost_basis:
                    d["unrealised_pl"] = (q.price - p.cost_basis) * p.quantity
                    d["unrealised_pl_pct"] = (q.price / p.cost_basis - 1) if p.cost_basis else None
                elif p.leg in ("cash_secured_put", "covered_call") and p.strike and p.expiration and p.premium:
                    dte = max((p.expiration - date.today()).days, 0)
                    d["days_to_expiry"] = dte
                    intrinsic = (
                        max(p.strike - q.price, 0.0) if p.leg == "cash_secured_put"
                        else max(q.price - p.strike, 0.0)
                    )
                    d["intrinsic_value"] = intrinsic
                    # If we sold the option, P&L vs current intrinsic is (premium - intrinsic) per share
                    d["unrealised_pl_per_share"] = p.premium - intrinsic
                    d["unrealised_pl"] = (p.premium - intrinsic) * 100 * p.quantity
            except Exception:
                d["live_price"] = None
        out.append(d)
    return out


@router.get("/summary")
def buying_power_summary(db: Session = Depends(get_db)):
    """Cash vs. capital tied up — so you can see free buying power at a glance.

    cash_secured_put legs reserve strike * 100 * contracts in cash.
    shares legs tie up cost_basis * quantity.
    """
    settings_row = db.get(AccountSettings, 1)
    cash_balance = settings_row.cash_balance if settings_row else 10000.0

    rows = db.query(Position).filter(Position.closed_at.is_(None)).all()
    csp_reserved = 0.0
    shares_value = 0.0
    for p in rows:
        if p.leg == "cash_secured_put" and p.strike:
            csp_reserved += p.strike * 100 * p.quantity
        elif p.leg == "shares" and p.cost_basis:
            shares_value += p.cost_basis * p.quantity

    return {
        "cash_balance": cash_balance,
        "csp_cash_reserved": csp_reserved,
        "shares_cost_value": shares_value,
        "free_buying_power": cash_balance - csp_reserved,
        "open_position_count": len(rows),
    }


@router.post("/", status_code=201)
def create_position(body: PositionIn, db: Session = Depends(get_db)):
    if body.leg not in ("cash_secured_put", "covered_call", "shares"):
        raise HTTPException(status_code=400, detail="invalid leg")
    p = Position(
        leg=body.leg,
        symbol=body.symbol.upper(),
        quantity=body.quantity,
        strike=body.strike,
        expiration=body.expiration,
        premium=body.premium,
        cost_basis=body.cost_basis,
        notes=body.notes,
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    return p.to_dict()


@router.delete("/{position_id}")
def close_position(position_id: int, db: Session = Depends(get_db)):
    p = db.get(Position, position_id)
    if not p:
        raise HTTPException(status_code=404, detail="not found")
    p.closed_at = datetime.utcnow()
    db.commit()
    return {"ok": True, "id": position_id}
