"""IV rank and percentile from historical realized + implied volatility.

True IV history requires an options-history provider (not yfinance). As a
pragmatic stand-in we use historical *realized* volatility (rolling 30-day
stdev of log returns, annualised) over the last year and rank today's chain
ATM IV against that distribution. This is a known proxy — it correlates well
with IV regime but isn't a substitute for a real IV-history feed. When you
swap in Tastytrade or Polygon, replace `_history_proxy` with their IV series.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

import numpy as np
import pandas as pd


@dataclass
class IVStats:
    current_iv: float          # decimal (ATM IV from today's chain)
    iv_rank: float             # 0-100, position within (low, high) of the year
    iv_percentile: float       # 0-100, % of days the proxy was below current
    series_low: float
    series_high: float
    series_mean: float
    proxy: str = "realized_vol_30d"  # documents what we ranked against


def _realized_vol_series(hist: pd.DataFrame, window: int = 30) -> pd.Series:
    if hist.empty or "Close" not in hist:
        return pd.Series(dtype=float)
    log_ret = np.log(hist["Close"] / hist["Close"].shift(1))
    rv = log_ret.rolling(window).std() * math.sqrt(252)
    return rv.dropna()


def iv_rank_and_percentile(
    current_iv: Optional[float],
    hist: pd.DataFrame,
    window: int = 30,
) -> Optional[IVStats]:
    """Returns None if we don't have enough history to compute a meaningful rank."""
    if current_iv is None or current_iv <= 0:
        return None
    rv = _realized_vol_series(hist, window=window)
    if rv.empty or len(rv) < 30:
        return None
    low = float(rv.min())
    high = float(rv.max())
    mean = float(rv.mean())
    if high == low:
        return None
    rank = 100.0 * (current_iv - low) / (high - low)
    rank = max(0.0, min(100.0, rank))
    pct = 100.0 * float((rv <= current_iv).sum()) / len(rv)
    return IVStats(
        current_iv=float(current_iv),
        iv_rank=rank,
        iv_percentile=pct,
        series_low=low,
        series_high=high,
        series_mean=mean,
    )


def atm_iv_from_chain(puts: list, calls: list, spot: float) -> Optional[float]:
    """Pick the ATM IV by averaging IVs of nearest call/put strike to spot."""
    def _nearest(rows):
        rows = [r for r in rows if r.implied_volatility]
        if not rows:
            return None
        rows.sort(key=lambda r: abs(r.strike - spot))
        return rows[0].implied_volatility

    cv = _nearest(calls)
    pv = _nearest(puts)
    if cv and pv:
        return (cv + pv) / 2
    return cv or pv
