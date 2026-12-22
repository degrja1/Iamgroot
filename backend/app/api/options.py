"""Options-chain routes (raw chains + computed Greeks + IV rank)."""
from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, HTTPException, Query

from app.analysis.greeks import black_scholes, time_to_expiry_years
from app.analysis.iv import atm_iv_from_chain, iv_rank_and_percentile
from app.data.factory import get_provider

router = APIRouter(prefix="/api/options", tags=["options"])


@router.get("/{symbol}/expirations")
def list_expirations(symbol: str):
    provider = get_provider()
    exps = provider.expirations(symbol)
    return {"symbol": symbol.upper(), "expirations": [d.isoformat() for d in exps]}


def _parse_date(s: str) -> date:
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail="expiration must be YYYY-MM-DD")


@router.get("/{symbol}/chain")
def get_chain(
    symbol: str,
    expiration: str = Query(..., description="YYYY-MM-DD"),
    include_greeks: bool = Query(True),
):
    exp = _parse_date(expiration)
    provider = get_provider()
    try:
        chain = provider.options_chain(symbol, exp)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Chain fetch failed: {e}")

    T = time_to_expiry_years(exp)

    def _row(c, opt_type):
        out = {
            "contract_symbol": c.contract_symbol,
            "strike": c.strike,
            "bid": c.bid,
            "ask": c.ask,
            "mid": c.mid,
            "last": c.last,
            "volume": c.volume,
            "open_interest": c.open_interest,
            "iv": c.implied_volatility,
            "in_the_money": c.in_the_money,
        }
        if include_greeks and c.implied_volatility and T > 0:
            g = black_scholes(chain.underlying_price, c.strike, T, c.implied_volatility, opt_type)
            out.update({
                "delta": g.delta,
                "gamma": g.gamma,
                "theta": g.theta,
                "vega": g.vega,
                "theo_price": g.theo_price,
            })
        return out

    return {
        "symbol": symbol.upper(),
        "expiration": expiration,
        "underlying_price": chain.underlying_price,
        "calls": [_row(c, "call") for c in chain.calls],
        "puts": [_row(p, "put") for p in chain.puts],
        "fetched_at": chain.fetched_at.isoformat(),
    }


@router.get("/{symbol}/iv-rank")
def iv_rank(symbol: str, history_period: str = Query("1y")):
    provider = get_provider()
    exps = provider.expirations(symbol)
    if not exps:
        raise HTTPException(status_code=404, detail="No options for this symbol")
    # Use the nearest >30d expiration as the "ATM IV today" anchor (avoid wonky weeklies)
    today = date.today()
    candidates = [e for e in exps if (e - today).days >= 25] or exps
    target_exp = candidates[0]
    chain = provider.options_chain(symbol, target_exp)
    atm_iv = atm_iv_from_chain(chain.puts, chain.calls, chain.underlying_price)
    hist = provider.history(symbol, period=history_period, interval="1d")
    stats = iv_rank_and_percentile(atm_iv, hist)
    if stats is None:
        raise HTTPException(status_code=404, detail="Insufficient data for IV rank")
    return {
        "symbol": symbol.upper(),
        "anchor_expiration": target_exp.isoformat(),
        "atm_iv": stats.current_iv,
        "iv_rank": stats.iv_rank,
        "iv_percentile": stats.iv_percentile,
        "series_low": stats.series_low,
        "series_high": stats.series_high,
        "series_mean": stats.series_mean,
        "proxy": stats.proxy,
    }
