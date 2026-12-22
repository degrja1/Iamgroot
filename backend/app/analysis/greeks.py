"""Black-Scholes option pricing and Greeks.

We compute Greeks ourselves rather than rely on the provider because:
  - yfinance doesn't return them
  - we want consistent values across providers
  - we need delta for probability-of-assignment

All inputs use decimal rates (0.05 = 5%) and years (T = days/365).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Optional

from scipy.stats import norm

from app.config import settings


@dataclass
class Greeks:
    delta: float
    gamma: float
    theta: float       # per-day (already divided by 365)
    vega: float        # per 1 vol point (i.e. per 0.01 change in IV)
    rho: float
    theo_price: float  # Black-Scholes theoretical mid


def _d1_d2(S: float, K: float, T: float, r: float, sigma: float) -> tuple[float, float]:
    if T <= 0 or sigma <= 0:
        raise ValueError("T and sigma must be positive")
    d1 = (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / (sigma * math.sqrt(T))
    d2 = d1 - sigma * math.sqrt(T)
    return d1, d2


def black_scholes(
    S: float,
    K: float,
    T: float,
    sigma: float,
    option_type: str,
    r: Optional[float] = None,
    q: float = 0.0,
) -> Greeks:
    """Compute Greeks + theoretical price.

    S: spot, K: strike, T: time-to-expiry in years, sigma: IV (decimal),
    option_type: 'call'|'put', r: risk-free rate (decimal), q: dividend yield.
    """
    r = settings.risk_free_rate if r is None else r
    if T <= 0:
        # At/after expiry: collapse to intrinsic.
        intrinsic = max(S - K, 0.0) if option_type == "call" else max(K - S, 0.0)
        return Greeks(
            delta=1.0 if (option_type == "call" and S > K) else (-1.0 if option_type == "put" and S < K else 0.0),
            gamma=0.0, theta=0.0, vega=0.0, rho=0.0, theo_price=intrinsic,
        )
    if sigma <= 0:
        sigma = 1e-6

    d1, d2 = _d1_d2(S, K, T, r - q, sigma)
    pdf_d1 = norm.pdf(d1)
    sqrtT = math.sqrt(T)
    disc_r = math.exp(-r * T)
    disc_q = math.exp(-q * T)

    if option_type == "call":
        price = S * disc_q * norm.cdf(d1) - K * disc_r * norm.cdf(d2)
        delta = disc_q * norm.cdf(d1)
        theta_annual = (
            -(S * disc_q * pdf_d1 * sigma) / (2 * sqrtT)
            - r * K * disc_r * norm.cdf(d2)
            + q * S * disc_q * norm.cdf(d1)
        )
        rho = K * T * disc_r * norm.cdf(d2) / 100.0  # per 1% rate move
    elif option_type == "put":
        price = K * disc_r * norm.cdf(-d2) - S * disc_q * norm.cdf(-d1)
        delta = -disc_q * norm.cdf(-d1)
        theta_annual = (
            -(S * disc_q * pdf_d1 * sigma) / (2 * sqrtT)
            + r * K * disc_r * norm.cdf(-d2)
            - q * S * disc_q * norm.cdf(-d1)
        )
        rho = -K * T * disc_r * norm.cdf(-d2) / 100.0
    else:
        raise ValueError(f"option_type must be 'call' or 'put', got {option_type!r}")

    gamma = disc_q * pdf_d1 / (S * sigma * sqrtT)
    vega = S * disc_q * pdf_d1 * sqrtT / 100.0   # per 1 vol point (0.01)
    theta_daily = theta_annual / 365.0

    return Greeks(
        delta=delta, gamma=gamma, theta=theta_daily, vega=vega, rho=rho, theo_price=price,
    )


def days_to_expiry(expiration: date, as_of: Optional[date] = None) -> int:
    as_of = as_of or date.today()
    return (expiration - as_of).days


def time_to_expiry_years(expiration: date, as_of: Optional[date] = None) -> float:
    return max(days_to_expiry(expiration, as_of), 0) / 365.0


def probability_itm(
    S: float, K: float, T: float, sigma: float, option_type: str, r: Optional[float] = None
) -> float:
    """Risk-neutral probability the option finishes in the money.

    For a put this is approximately the probability of assignment to a CSP seller.
    """
    r = settings.risk_free_rate if r is None else r
    if T <= 0 or sigma <= 0:
        if option_type == "call":
            return 1.0 if S > K else 0.0
        return 1.0 if S < K else 0.0
    _, d2 = _d1_d2(S, K, T, r, sigma)
    return float(norm.cdf(-d2) if option_type == "put" else norm.cdf(d2))
