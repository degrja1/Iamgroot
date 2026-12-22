"""Wheel strategy calculators.

Direct ports of the two Excel workspaces you use today, with Greeks and
probability of assignment added so each row tells you not just the dollar
math but how risky the strike actually is.

Two entry points:
  - cash_secured_put_ladder(...)  -> mirrors "Put Option Premium Strategy"
  - covered_call_ladder(...)      -> mirrors "Covered Call Strategy"

Both return a list of `StrikeRow` dicts ready to JSON-serialize for the UI.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
from typing import Optional

from app.analysis.greeks import (
    black_scholes,
    probability_itm,
    time_to_expiry_years,
)
from app.data.provider import OptionContract


# ---------- Cash-Secured Put --------------------------------------------------

@dataclass
class CSPRow:
    strike: float
    bid: Optional[float]
    ask: Optional[float]
    mid: Optional[float]
    last: Optional[float]
    iv: Optional[float]
    delta: Optional[float]
    theta: Optional[float]
    prob_assignment: Optional[float]      # 0..1
    pct_below_spot: float                  # how far OTM (negative = ITM)
    # ---- per-1-contract sizing (the "variance" view) ---------------------
    premium_per_contract: float            # premium * 100
    capital_per_contract: float            # strike * 100
    # ---- max-contracts sizing given available cash -----------------------
    contracts: int
    capital_required: float                # strike * 100 * contracts
    premium_received: float                # premium * 100 * contracts
    roi: float                             # premium / capital_required (same per-1 and max)
    annualised_roi: Optional[float]        # roi * 365/days_to_expiry
    stop_loss_short_sell: float            # excel: strike * (1 - 0.04) by default
    open_interest: Optional[int]
    volume: Optional[int]
    contract_symbol: str


def cash_secured_put_ladder(
    spot: float,
    expiration: date,
    puts: list[OptionContract],
    investment: float,
    target_discount_pct: float = 0.08,
    strike_window_pct: float = 0.15,
    stop_loss_pct: float = 0.04,
    anchor_strike: Optional[float] = None,
) -> dict:
    """Build a CSP candidate table around the target strike.

    spot:                  underlying price
    expiration:            chain expiration
    puts:                  list of put OptionContract for this expiration
    investment:            cash available (used to size # contracts)
    target_discount_pct:   centre the strike ladder at this % below spot (Excel default 8%)
    strike_window_pct:     show strikes within +/- this band around the target
    stop_loss_pct:         where to draw the short-sell stop if assigned (Excel default 4%)
    anchor_strike:         if given, centre the strike window on this exact strike
                           (used by the click-through from the Chain tab)
    """
    if not puts:
        return {"rows": [], "target_strike": None, "spot": spot, "expiration": expiration.isoformat()}

    if anchor_strike is not None:
        target_strike = float(anchor_strike)
        window_lo = target_strike * (1.0 - strike_window_pct)
        window_hi = target_strike * (1.0 + strike_window_pct)
    else:
        target_strike = spot * (1.0 - target_discount_pct)
        window_lo = spot * (1.0 - target_discount_pct - strike_window_pct / 2)
        window_hi = spot * (1.0 - target_discount_pct + strike_window_pct / 2)

    T = time_to_expiry_years(expiration)
    dte = max((expiration - date.today()).days, 0)

    rows: list[dict] = []
    candidates = [p for p in puts if window_lo <= p.strike <= window_hi]
    if not candidates:
        # widen if user picked a too-narrow window
        candidates = sorted(puts, key=lambda p: abs(p.strike - target_strike))[:8]

    for p in sorted(candidates, key=lambda x: x.strike):
        mid = p.mid
        premium_per_share = mid if mid is not None else (p.last or 0.0)
        if premium_per_share is None:
            premium_per_share = 0.0

        # Sizing — how many contracts can `investment` actually secure?
        cost_per_contract = p.strike * 100
        max_contracts = int(investment // cost_per_contract) if cost_per_contract > 0 else 0
        contracts = max(max_contracts, 1)  # always show at least 1-lot economics

        capital_required = p.strike * 100 * contracts
        premium_received = premium_per_share * 100 * contracts
        premium_per_contract = premium_per_share * 100
        capital_per_contract = p.strike * 100
        roi = premium_received / capital_required if capital_required else 0.0
        annualised = roi * (365.0 / dte) if dte > 0 else None

        # Greeks + assignment probability — use chain IV if present
        delta = theta = prob_a = None
        if p.implied_volatility and T > 0:
            g = black_scholes(spot, p.strike, T, p.implied_volatility, "put")
            delta = g.delta
            theta = g.theta * 100 * contracts   # per day, per position
            prob_a = probability_itm(spot, p.strike, T, p.implied_volatility, "put")

        rows.append(
            asdict(
                CSPRow(
                    strike=p.strike,
                    bid=p.bid,
                    ask=p.ask,
                    mid=mid,
                    last=p.last,
                    iv=p.implied_volatility,
                    delta=delta,
                    theta=theta,
                    prob_assignment=prob_a,
                    pct_below_spot=(spot - p.strike) / spot,
                    premium_per_contract=premium_per_contract,
                    capital_per_contract=capital_per_contract,
                    contracts=contracts,
                    capital_required=capital_required,
                    premium_received=premium_received,
                    roi=roi,
                    annualised_roi=annualised,
                    stop_loss_short_sell=p.strike * (1 - stop_loss_pct),
                    open_interest=p.open_interest,
                    volume=p.volume,
                    contract_symbol=p.contract_symbol,
                )
            )
        )

    return {
        "spot": spot,
        "expiration": expiration.isoformat(),
        "days_to_expiry": dte,
        "target_strike": target_strike,
        "target_discount_pct": target_discount_pct,
        "rows": rows,
    }


# ---------- Covered Call ------------------------------------------------------

@dataclass
class CCRow:
    strike: float
    bid: Optional[float]
    ask: Optional[float]
    mid: Optional[float]
    last: Optional[float]
    iv: Optional[float]
    delta: Optional[float]
    theta: Optional[float]
    prob_assignment: Optional[float]
    pct_above_spot: float                  # % move before called away
    # ---- per-1-contract sizing -------------------------------------------
    premium_per_contract: float            # premium * 100
    total_return_per_contract_if_called: float  # premium + (strike - cost) * 100, per 1 contract
    # ---- max-contracts sizing (shares_owned // 100) ----------------------
    premium_received: float                # premium * 100 * contracts
    return_pct_from_premium: float
    return_dollar_from_shares_if_called: float
    return_pct_from_shares_if_called: float
    total_return_if_called: float
    total_return_pct_if_called: float
    open_interest: Optional[int]
    volume: Optional[int]
    contract_symbol: str


def covered_call_ladder(
    spot: float,
    expiration: date,
    calls: list[OptionContract],
    shares_owned: int,
    cost_basis_per_share: float,
    strike_window_pct: float = 0.15,
    anchor_strike: Optional[float] = None,
) -> dict:
    """Build a CC strike ladder for a position the user already owns.

    Shows for each strike: premium received, return if shares are called away,
    return if not, plus the % the stock has to move before assignment.
    """
    if shares_owned <= 0:
        return {"rows": [], "spot": spot, "expiration": expiration.isoformat()}

    contracts = shares_owned // 100
    if contracts < 1:
        return {
            "rows": [],
            "spot": spot,
            "expiration": expiration.isoformat(),
            "warning": "Need at least 100 shares to write a covered call.",
        }

    T = time_to_expiry_years(expiration)
    dte = max((expiration - date.today()).days, 0)
    if anchor_strike is not None:
        anchor = float(anchor_strike)
        window_lo = anchor * (1.0 - strike_window_pct)
        window_hi = anchor * (1.0 + strike_window_pct)
    else:
        window_lo = spot * (1.0 - strike_window_pct / 2)
        window_hi = spot * (1.0 + strike_window_pct)

    cost_basis_total = cost_basis_per_share * shares_owned

    rows: list[dict] = []
    candidates = [c for c in calls if window_lo <= c.strike <= window_hi]
    if not candidates:
        candidates = sorted(calls, key=lambda c: abs(c.strike - spot))[:10]

    for c in sorted(candidates, key=lambda x: x.strike):
        mid = c.mid
        premium_per_share = mid if mid is not None else (c.last or 0.0) or 0.0

        premium_received = premium_per_share * 100 * contracts
        return_pct_from_premium = premium_received / cost_basis_total if cost_basis_total else 0.0

        # If called away: shares are sold at strike
        proceeds_if_called = c.strike * 100 * contracts
        return_dollar_from_shares = proceeds_if_called - (cost_basis_per_share * 100 * contracts)
        return_pct_from_shares = (
            return_dollar_from_shares / (cost_basis_per_share * 100 * contracts)
            if cost_basis_per_share > 0
            else 0.0
        )

        total_dollar = premium_received + return_dollar_from_shares
        total_pct = total_dollar / cost_basis_total if cost_basis_total else 0.0

        delta = theta = prob_a = None
        if c.implied_volatility and T > 0:
            g = black_scholes(spot, c.strike, T, c.implied_volatility, "call")
            delta = g.delta
            theta = g.theta * 100 * contracts
            prob_a = probability_itm(spot, c.strike, T, c.implied_volatility, "call")

        # Per-1-contract economics (always the same regardless of how many you sell)
        premium_per_contract = premium_per_share * 100
        shares_pl_per_100 = (c.strike - cost_basis_per_share) * 100
        total_per_contract = premium_per_contract + shares_pl_per_100

        rows.append(
            asdict(
                CCRow(
                    strike=c.strike,
                    bid=c.bid,
                    ask=c.ask,
                    mid=mid,
                    last=c.last,
                    iv=c.implied_volatility,
                    delta=delta,
                    theta=theta,
                    prob_assignment=prob_a,
                    pct_above_spot=(c.strike - spot) / spot,
                    premium_per_contract=premium_per_contract,
                    total_return_per_contract_if_called=total_per_contract,
                    premium_received=premium_received,
                    return_pct_from_premium=return_pct_from_premium,
                    return_dollar_from_shares_if_called=return_dollar_from_shares,
                    return_pct_from_shares_if_called=return_pct_from_shares,
                    total_return_if_called=total_dollar,
                    total_return_pct_if_called=total_pct,
                    open_interest=c.open_interest,
                    volume=c.volume,
                    contract_symbol=c.contract_symbol,
                )
            )
        )

    return {
        "spot": spot,
        "expiration": expiration.isoformat(),
        "days_to_expiry": dte,
        "shares_owned": shares_owned,
        "contracts_writable": contracts,
        "cost_basis_per_share": cost_basis_per_share,
        "current_position_value": spot * shares_owned,
        "current_unrealised_pl": (spot - cost_basis_per_share) * shares_owned,
        "rows": rows,
    }


# ---------- Roll comparison (CC) ---------------------------------------------

def covered_call_roll(
    current_strike: float,
    current_premium_paid_to_close: float,
    new_premium_received: float,
    shares: int,
    new_strike: float,
    cost_basis_per_share: float,
) -> dict:
    """Replicates the 'CC roll' block in the Excel.

    current_premium_paid_to_close: cost (per share) to buy back the existing CC
    new_premium_received: per share, for the new (rolled) CC
    """
    contracts = shares // 100
    cost_to_close = current_premium_paid_to_close * 100 * contracts
    proceeds_new = new_premium_received * 100 * contracts
    net_option_pl = proceeds_new - cost_to_close

    # If shares are called away at the NEW strike
    shares_pl_if_called = (new_strike - cost_basis_per_share) * 100 * contracts

    return {
        "contracts": contracts,
        "cost_to_close_current_cc": cost_to_close,
        "proceeds_from_new_cc": proceeds_new,
        "net_option_pl_from_roll": net_option_pl,
        "shares_pl_if_called_at_new_strike": shares_pl_if_called,
        "total_pl_if_called": net_option_pl + shares_pl_if_called,
    }
