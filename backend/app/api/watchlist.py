"""Watchlist CRUD + alert evaluation."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.analysis.iv import atm_iv_from_chain, iv_rank_and_percentile
from app.data.factory import get_provider
from app.db.database import get_db
from app.db.models import WatchlistItem

router = APIRouter(prefix="/api/watchlist", tags=["watchlist"])


class WatchlistIn(BaseModel):
    symbol: str
    target_discount_pct: float = 0.08
    iv_rank_min: Optional[float] = None
    price_below: Optional[float] = None
    price_above: Optional[float] = None
    notes: Optional[str] = None


@router.get("/")
def list_items(db: Session = Depends(get_db)):
    return [i.to_dict() for i in db.query(WatchlistItem).order_by(WatchlistItem.symbol).all()]


@router.post("/", status_code=201)
def add_item(body: WatchlistIn, db: Session = Depends(get_db)):
    sym = body.symbol.upper()
    existing = db.query(WatchlistItem).filter(WatchlistItem.symbol == sym).first()
    if existing:
        raise HTTPException(status_code=409, detail="symbol already on watchlist")
    item = WatchlistItem(
        symbol=sym,
        target_discount_pct=body.target_discount_pct,
        iv_rank_min=body.iv_rank_min,
        price_below=body.price_below,
        price_above=body.price_above,
        notes=body.notes,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item.to_dict()


@router.delete("/{item_id}")
def delete_item(item_id: int, db: Session = Depends(get_db)):
    item = db.get(WatchlistItem, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="not found")
    db.delete(item)
    db.commit()
    return {"ok": True}


@router.get("/alerts")
def evaluate_alerts(db: Session = Depends(get_db)):
    """Return any watchlist items whose live snapshot crosses their alert thresholds."""
    provider = get_provider()
    triggered: list[dict] = []
    items = db.query(WatchlistItem).filter(WatchlistItem.enabled.is_(True)).all()
    for it in items:
        try:
            q = provider.quote(it.symbol)
        except Exception:
            continue
        reasons: list[str] = []
        if it.price_below is not None and q.price <= it.price_below:
            reasons.append(f"price ${q.price:.2f} ≤ alert ${it.price_below:.2f}")
        if it.price_above is not None and q.price >= it.price_above:
            reasons.append(f"price ${q.price:.2f} ≥ alert ${it.price_above:.2f}")
        if it.iv_rank_min is not None:
            try:
                exps = provider.expirations(it.symbol)
                from datetime import date as _d
                today = _d.today()
                cands = [e for e in exps if (e - today).days >= 25] or exps
                if cands:
                    chain = provider.options_chain(it.symbol, cands[0])
                    atm = atm_iv_from_chain(chain.puts, chain.calls, chain.underlying_price)
                    hist = provider.history(it.symbol, period="1y", interval="1d")
                    stats = iv_rank_and_percentile(atm, hist)
                    if stats and stats.iv_rank >= it.iv_rank_min:
                        reasons.append(f"IV rank {stats.iv_rank:.0f} ≥ alert {it.iv_rank_min:.0f}")
            except Exception:
                pass
        if reasons:
            triggered.append({"symbol": it.symbol, "price": q.price, "reasons": reasons})
    return {"triggered": triggered}
