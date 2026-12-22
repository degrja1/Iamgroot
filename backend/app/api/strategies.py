"""Strategy-calculator routes — CSP scanner & CC manager."""
from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, HTTPException, Query

from app.analysis.strategies import (
    cash_secured_put_ladder,
    covered_call_ladder,
    covered_call_roll,
)
from app.data.factory import get_provider

router = APIRouter(prefix="/api/strategies", tags=["strategies"])


def _parse_date(s: str) -> date:
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail="expiration must be YYYY-MM-DD")


@router.get("/csp/{symbol}")
def csp_scanner(
    symbol: str,
    expiration: str = Query(..., description="YYYY-MM-DD"),
    investment: float = Query(10000.0, gt=0),
    target_discount_pct: float = Query(0.08, ge=0, le=0.95),
    strike_window_pct: float = Query(0.15, gt=0, le=0.5),
    stop_loss_pct: float = Query(0.04, ge=0, le=0.5),
    anchor_strike: float = Query(None, gt=0, description="If set, centre window on this exact strike"),
):
    """Cash-Secured Put strike ladder (Excel: 'Put Option Premium Strategy')."""
    provider = get_provider()
    exp = _parse_date(expiration)
    try:
        chain = provider.options_chain(symbol, exp)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Chain fetch failed: {e}")
    result = cash_secured_put_ladder(
        spot=chain.underlying_price,
        expiration=exp,
        puts=chain.puts,
        investment=investment,
        target_discount_pct=target_discount_pct,
        strike_window_pct=strike_window_pct,
        stop_loss_pct=stop_loss_pct,
        anchor_strike=anchor_strike,
    )
    result["symbol"] = symbol.upper()
    result["investment"] = investment
    return result


@router.get("/cc/{symbol}")
def cc_manager(
    symbol: str,
    expiration: str = Query(..., description="YYYY-MM-DD"),
    shares_owned: int = Query(..., gt=0),
    cost_basis: float = Query(..., gt=0),
    strike_window_pct: float = Query(0.15, gt=0, le=0.5),
    anchor_strike: float = Query(None, gt=0, description="If set, centre window on this exact strike"),
):
    """Covered Call strike ladder (Excel: 'Covered Call Strategy')."""
    provider = get_provider()
    exp = _parse_date(expiration)
    try:
        chain = provider.options_chain(symbol, exp)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Chain fetch failed: {e}")
    result = covered_call_ladder(
        spot=chain.underlying_price,
        expiration=exp,
        calls=chain.calls,
        shares_owned=shares_owned,
        cost_basis_per_share=cost_basis,
        strike_window_pct=strike_window_pct,
        anchor_strike=anchor_strike,
    )
    result["symbol"] = symbol.upper()
    return result


@router.get("/cc-roll")
def cc_roll(
    current_strike: float = Query(..., gt=0),
    current_premium_paid_to_close: float = Query(..., ge=0),
    new_premium_received: float = Query(..., ge=0),
    shares: int = Query(..., gt=0),
    new_strike: float = Query(..., gt=0),
    cost_basis: float = Query(..., gt=0),
):
    return covered_call_roll(
        current_strike=current_strike,
        current_premium_paid_to_close=current_premium_paid_to_close,
        new_premium_received=new_premium_received,
        shares=shares,
        new_strike=new_strike,
        cost_basis_per_share=cost_basis,
    )
