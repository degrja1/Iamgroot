"""Smart Money Zones — Peter DiCarlo's trend + Fibonacci-retracement strategy.

Pipeline:
1. Pivot-based swing detection — a bar is a swing high if its High is strictly
   greater than every bar within `lookback` on both sides (same for lows).
2. Trend confirmation from the last few swings:
     - Uptrend  = higher highs AND higher lows
     - Downtrend = lower highs AND lower lows
     - Otherwise = neutral
3. 4-candle close in the trend direction — DiCarlo's confirmation rule.
4. Fibonacci retracement from the last completed swing (swing_low → swing_high
   for uptrend, mirror for downtrend). Levels: 0.618, 0.786, 0.816.
5. Smart Money Zone = the narrow band between 0.786 and 0.816 retracement.
6. Current-price position vs. the zone + a wheel-strategy signal:
     - Uptrend + in zone  → CSP setup (sell puts near this level)
     - Downtrend + in zone → CC setup (sell calls at this resistance)

All inputs are a daily (or weekly) OHLCV DataFrame indexed by date.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Optional

import pandas as pd


@dataclass
class SwingPoint:
    date: str
    price: float
    kind: str  # 'high' | 'low'


@dataclass
class HistoricalZone:
    """A previously-formed Smart Money Zone with its outcome tracked.

    kind:            'buy' (uptrend pullback zone) | 'sell' (downtrend rally zone)
    activated_date:  when the zone became valid (the swing-high/low anchor date)
    reached:         did price enter the zone band?
    reached_date:    the first bar that touched the band (None if never reached)
    outcome:         'held'    = reached and the trend continued (next swing in same direction)
                     'broken'  = price blew through swing_low/high invalidating the thesis
                     'pending' = reached but outcome unresolved, or never reached
    """
    kind: str
    swing_high: float
    swing_low: float
    swing_high_date: str
    swing_low_date: str
    zone_lo: float
    zone_hi: float
    activated_date: str
    reached: bool
    reached_date: Optional[str]
    outcome: str
    outcome_date: Optional[str]


@dataclass
class StructureSummary:
    """Overall market structure from the last few swings."""
    label: str          # 'bullish' | 'bearish' | 'neutral'
    rationale: str
    hh_count: int       # count of ascending high→high transitions
    hl_count: int       # count of ascending low→low transitions
    lh_count: int       # count of descending high→high transitions
    ll_count: int       # count of descending low→low transitions


@dataclass
class SmartMoneyZone:
    trend: str                           # 'uptrend' | 'downtrend' | 'neutral'
    swings: list[dict]                   # last 6 swing points for display
    swing_low: Optional[float]
    swing_high: Optional[float]
    swing_low_date: Optional[str]
    swing_high_date: Optional[str]
    fib_levels: dict                     # {'0.0': ..., '0.618': ..., '0.786': ..., '0.816': ..., '1.0': ...}
    zone_lo: Optional[float]             # bottom of the Smart Money Zone band
    zone_hi: Optional[float]             # top of the Smart Money Zone band
    current_price: float
    position: str                        # 'above_zone' | 'in_zone' | 'below_zone' | 'no_signal'
    four_candle_confirmed: bool
    signal: str                          # human-readable interpretation
    signal_action: str                   # 'csp' | 'cc' | 'wait' | 'none'
    confidence: str                      # 'high' | 'medium' | 'low'
    interval: str                        # '1d' | '1wk'
    historical_zones: list = field(default_factory=list)  # list[HistoricalZone-as-dict]
    structure: Optional[dict] = None     # StructureSummary as dict

    def to_dict(self) -> dict:
        return asdict(self)


# ---------- swing detection ------------------------------------------------

def _find_swings(df: pd.DataFrame, lookback: int = 5) -> list[SwingPoint]:
    """Pivot swings: strict greater-than on both sides within `lookback` bars."""
    swings: list[SwingPoint] = []
    if len(df) < 2 * lookback + 1:
        return swings
    highs = df["High"].values
    lows = df["Low"].values
    dates = [d.strftime("%Y-%m-%d") for d in df.index]
    for i in range(lookback, len(df) - lookback):
        left_h = highs[i - lookback:i]
        right_h = highs[i + 1:i + lookback + 1]
        left_l = lows[i - lookback:i]
        right_l = lows[i + 1:i + lookback + 1]
        if highs[i] > max(left_h) and highs[i] > max(right_h):
            swings.append(SwingPoint(dates[i], float(highs[i]), "high"))
        if lows[i] < min(left_l) and lows[i] < min(right_l):
            swings.append(SwingPoint(dates[i], float(lows[i]), "low"))
    return swings


# ---------- trend classification -------------------------------------------

def _classify_trend(swings: list[SwingPoint]) -> str:
    """Last 2+ highs ascending AND last 2+ lows ascending = uptrend (mirror for down)."""
    highs = [s for s in swings if s.kind == "high"][-3:]
    lows = [s for s in swings if s.kind == "low"][-3:]
    if len(highs) < 2 or len(lows) < 2:
        return "neutral"
    hh = all(highs[i].price < highs[i + 1].price for i in range(len(highs) - 1))
    hl = all(lows[i].price < lows[i + 1].price for i in range(len(lows) - 1))
    lh = all(highs[i].price > highs[i + 1].price for i in range(len(highs) - 1))
    ll = all(lows[i].price > lows[i + 1].price for i in range(len(lows) - 1))
    if hh and hl:
        return "uptrend"
    if lh and ll:
        return "downtrend"
    return "neutral"


# ---------- 4-candle confirmation ------------------------------------------

def _four_candle_confirmation(df: pd.DataFrame, trend: str) -> bool:
    """4 consecutive candles closing in the trend direction (3 up/down transitions)."""
    if len(df) < 5 or trend == "neutral":
        return False
    closes = df["Close"].tail(5).values
    if trend == "uptrend":
        return all(closes[i + 1] > closes[i] for i in range(3))
    if trend == "downtrend":
        return all(closes[i + 1] < closes[i] for i in range(3))
    return False


# ---------- historical zone scan -------------------------------------------

def _find_historical_zones(swings: list[SwingPoint], df: pd.DataFrame) -> list[HistoricalZone]:
    """Walk every swing high (buy zone) and every swing low (sell zone) and
    reconstruct what the SMZ would have been at that moment. Then play forward
    through subsequent bars to see whether price entered the zone and whether
    the trend continued (held) or inverted (broken).

    This gives the user a backtest-style record of past zones with outcomes.
    """
    zones: list[HistoricalZone] = []
    if df.empty or len(swings) < 2:
        return zones

    highs = [s for s in swings if s.kind == "high"]
    lows = [s for s in swings if s.kind == "low"]
    date_strs = [d.strftime("%Y-%m-%d") for d in df.index]
    date_lookup = {d: i for i, d in enumerate(date_strs)}

    def _scan_forward(start_date: str, end_date: Optional[str]):
        """Yield (date_str, low, high) for each bar strictly after start_date
        up to and including end_date (or EOF)."""
        start_i = date_lookup.get(start_date, -1) + 1
        end_i = date_lookup.get(end_date, len(date_strs) - 1) if end_date else len(date_strs) - 1
        for i in range(start_i, end_i + 1):
            yield date_strs[i], float(df["Low"].iloc[i]), float(df["High"].iloc[i])

    # Buy zones — each swing high anchors one, drawn from the preceding swing low
    for i, h in enumerate(highs):
        earlier_lows = [s for s in lows if s.date < h.date]
        if not earlier_lows:
            continue
        sl = earlier_lows[-1]
        rng = h.price - sl.price
        if rng <= 0:
            continue
        zone_hi = h.price - 0.786 * rng
        zone_lo = h.price - 0.816 * rng
        next_h = highs[i + 1] if i + 1 < len(highs) else None

        reached = False
        reached_date: Optional[str] = None
        outcome = "pending"
        outcome_date: Optional[str] = None

        for d, low, high in _scan_forward(h.date, next_h.date if next_h else None):
            if low <= zone_hi and high >= zone_lo:
                if not reached:
                    reached = True
                    reached_date = d
            # Broken if price drops below the anchor swing low after being in the zone
            if reached and low < sl.price:
                outcome = "broken"
                outcome_date = d
                break

        if outcome == "pending" and reached and next_h and next_h.price > h.price:
            outcome = "held"
            outcome_date = next_h.date

        zones.append(HistoricalZone(
            kind="buy", swing_high=h.price, swing_low=sl.price,
            swing_high_date=h.date, swing_low_date=sl.date,
            zone_lo=zone_lo, zone_hi=zone_hi, activated_date=h.date,
            reached=reached, reached_date=reached_date,
            outcome=outcome, outcome_date=outcome_date,
        ))

    # Sell zones — each swing low anchors one, drawn from the preceding swing high
    for i, l in enumerate(lows):
        earlier_highs = [s for s in highs if s.date < l.date]
        if not earlier_highs:
            continue
        sh = earlier_highs[-1]
        rng = sh.price - l.price
        if rng <= 0:
            continue
        zone_lo = l.price + 0.786 * rng
        zone_hi = l.price + 0.816 * rng
        next_l = lows[i + 1] if i + 1 < len(lows) else None

        reached = False
        reached_date: Optional[str] = None
        outcome = "pending"
        outcome_date: Optional[str] = None

        for d, low, high in _scan_forward(l.date, next_l.date if next_l else None):
            if high >= zone_lo and low <= zone_hi:
                if not reached:
                    reached = True
                    reached_date = d
            if reached and high > sh.price:
                outcome = "broken"
                outcome_date = d
                break

        if outcome == "pending" and reached and next_l and next_l.price < l.price:
            outcome = "held"
            outcome_date = next_l.date

        zones.append(HistoricalZone(
            kind="sell", swing_high=sh.price, swing_low=l.price,
            swing_high_date=sh.date, swing_low_date=l.date,
            zone_lo=zone_lo, zone_hi=zone_hi, activated_date=l.date,
            reached=reached, reached_date=reached_date,
            outcome=outcome, outcome_date=outcome_date,
        ))

    zones.sort(key=lambda z: z.activated_date)
    return zones


# ---------- structure summary ----------------------------------------------

def _structure_summary(swings: list[SwingPoint]) -> StructureSummary:
    """Classify overall structure from the most recent 4 swing highs + lows."""
    highs = [s for s in swings if s.kind == "high"][-4:]
    lows = [s for s in swings if s.kind == "low"][-4:]
    hh = sum(1 for i in range(len(highs) - 1) if highs[i + 1].price > highs[i].price)
    lh = sum(1 for i in range(len(highs) - 1) if highs[i + 1].price < highs[i].price)
    hl = sum(1 for i in range(len(lows) - 1) if lows[i + 1].price > lows[i].price)
    ll = sum(1 for i in range(len(lows) - 1) if lows[i + 1].price < lows[i].price)

    if hh + hl > lh + ll and hh >= 1 and hl >= 1:
        label = "bullish"
        rationale = f"Bullish structure — {hh} higher high{'s' if hh != 1 else ''} and {hl} higher low{'s' if hl != 1 else ''} dominate the recent swings."
    elif lh + ll > hh + hl and lh >= 1 and ll >= 1:
        label = "bearish"
        rationale = f"Bearish structure — {lh} lower high{'s' if lh != 1 else ''} and {ll} lower low{'s' if ll != 1 else ''} dominate the recent swings."
    else:
        label = "neutral"
        rationale = (f"Mixed structure — {hh}HH/{lh}LH on the high side, {hl}HL/{ll}LL on the low side. "
                     "Wait for a cleaner break.")
    return StructureSummary(label=label, rationale=rationale,
                            hh_count=hh, hl_count=hl, lh_count=lh, ll_count=ll)


# ---------- main entry -----------------------------------------------------

def compute_smart_money_zone(df: pd.DataFrame, lookback: int = 5, interval: str = "1d") -> SmartMoneyZone:
    """One-shot analysis — core state + historical zones + overall structure."""
    result = _compute_core(df, lookback, interval)
    if not df.empty and len(df) >= 2 * lookback + 2:
        swings = _find_swings(df, lookback)
        if swings:
            result.historical_zones = [asdict(z) for z in _find_historical_zones(swings, df)]
            result.structure = asdict(_structure_summary(swings))
    return result


def _compute_core(df: pd.DataFrame, lookback: int = 5, interval: str = "1d") -> SmartMoneyZone:
    """Core state — current trend, current zone, position, signal."""
    empty = SmartMoneyZone(
        trend="neutral", swings=[], swing_low=None, swing_high=None,
        swing_low_date=None, swing_high_date=None, fib_levels={},
        zone_lo=None, zone_hi=None, current_price=0.0,
        position="no_signal", four_candle_confirmed=False,
        signal="Insufficient data.", signal_action="none",
        confidence="low", interval=interval,
    )
    if df.empty or len(df) < 2 * lookback + 2:
        return empty

    swings = _find_swings(df, lookback)
    trend = _classify_trend(swings)
    four_candle = _four_candle_confirmation(df, trend)
    current_price = float(df["Close"].iloc[-1])
    swing_dicts = [{"date": s.date, "price": s.price, "kind": s.kind} for s in swings[-8:]]

    highs = [s for s in swings if s.kind == "high"]
    lows = [s for s in swings if s.kind == "low"]

    if trend == "uptrend" and highs and lows:
        last_high = highs[-1]
        # Fib is drawn from the swing_low that preceded this swing_high
        earlier_lows = [s for s in lows if s.date < last_high.date]
        if not earlier_lows:
            return SmartMoneyZone(
                trend=trend, swings=swing_dicts, swing_low=None, swing_high=last_high.price,
                swing_low_date=None, swing_high_date=last_high.date, fib_levels={},
                zone_lo=None, zone_hi=None, current_price=current_price,
                position="no_signal", four_candle_confirmed=four_candle,
                signal="Uptrend swing high found but no preceding swing low yet.",
                signal_action="wait", confidence="low", interval=interval,
            )
        last_low = earlier_lows[-1]
        swing_high = last_high.price
        swing_low = last_low.price
        rng = swing_high - swing_low
        fib_levels = {
            "0.0": swing_high,
            "0.618": swing_high - 0.618 * rng,
            "0.786": swing_high - 0.786 * rng,
            "0.816": swing_high - 0.816 * rng,
            "1.0": swing_low,
        }
        zone_hi = fib_levels["0.786"]
        zone_lo = fib_levels["0.816"]
        if current_price > zone_hi:
            position = "above_zone"
            signal = ("Uptrend confirmed but price is above the Smart Money Zone. "
                      "Wait for a pullback into the zone before selling cash-secured puts.")
            signal_action = "wait"
            confidence = "medium" if four_candle else "low"
        elif zone_lo <= current_price <= zone_hi:
            position = "in_zone"
            signal = ("Price is inside the Smart Money Zone with a confirmed uptrend — "
                      "classic setup for selling cash-secured puts at or just below this level.")
            signal_action = "csp"
            confidence = "high" if four_candle else "medium"
        else:
            position = "below_zone"
            signal = ("Price has broken below the Smart Money Zone — the uptrend thesis "
                      "may be weakening. Hold off on new CSPs until trend re-establishes.")
            signal_action = "wait"
            confidence = "low"

        return SmartMoneyZone(
            trend=trend, swings=swing_dicts,
            swing_low=swing_low, swing_high=swing_high,
            swing_low_date=last_low.date, swing_high_date=last_high.date,
            fib_levels=fib_levels, zone_lo=zone_lo, zone_hi=zone_hi,
            current_price=current_price, position=position,
            four_candle_confirmed=four_candle, signal=signal,
            signal_action=signal_action, confidence=confidence, interval=interval,
        )

    if trend == "downtrend" and highs and lows:
        last_low = lows[-1]
        earlier_highs = [s for s in highs if s.date < last_low.date]
        if not earlier_highs:
            return SmartMoneyZone(
                trend=trend, swings=swing_dicts, swing_low=last_low.price, swing_high=None,
                swing_low_date=last_low.date, swing_high_date=None, fib_levels={},
                zone_lo=None, zone_hi=None, current_price=current_price,
                position="no_signal", four_candle_confirmed=four_candle,
                signal="Downtrend swing low found but no preceding swing high yet.",
                signal_action="wait", confidence="low", interval=interval,
            )
        last_high = earlier_highs[-1]
        swing_high = last_high.price
        swing_low = last_low.price
        rng = swing_high - swing_low
        # In a downtrend the retracement moves UP from the swing low
        fib_levels = {
            "0.0": swing_low,
            "0.618": swing_low + 0.618 * rng,
            "0.786": swing_low + 0.786 * rng,
            "0.816": swing_low + 0.816 * rng,
            "1.0": swing_high,
        }
        zone_lo = fib_levels["0.786"]
        zone_hi = fib_levels["0.816"]
        if current_price < zone_lo:
            position = "below_zone"
            signal = ("Downtrend confirmed but price is below the Smart Money Zone. "
                      "Wait for a rally into the zone before selling covered calls.")
            signal_action = "wait"
            confidence = "medium" if four_candle else "low"
        elif zone_lo <= current_price <= zone_hi:
            position = "in_zone"
            signal = ("Price is inside the Smart Money Zone with a confirmed downtrend — "
                      "setup for selling covered calls at or just above this resistance.")
            signal_action = "cc"
            confidence = "high" if four_candle else "medium"
        else:
            position = "above_zone"
            signal = ("Price broke above the Smart Money Zone — the downtrend thesis may "
                      "be reversing. Hold off on new CCs until the trend reconfirms.")
            signal_action = "wait"
            confidence = "low"

        return SmartMoneyZone(
            trend=trend, swings=swing_dicts,
            swing_low=swing_low, swing_high=swing_high,
            swing_low_date=last_low.date, swing_high_date=last_high.date,
            fib_levels=fib_levels, zone_lo=zone_lo, zone_hi=zone_hi,
            current_price=current_price, position=position,
            four_candle_confirmed=four_candle, signal=signal,
            signal_action=signal_action, confidence=confidence, interval=interval,
        )

    # Neutral
    return SmartMoneyZone(
        trend="neutral", swings=swing_dicts, swing_low=None, swing_high=None,
        swing_low_date=None, swing_high_date=None, fib_levels={},
        zone_lo=None, zone_hi=None, current_price=current_price,
        position="no_signal", four_candle_confirmed=False,
        signal="No confirmed trend — need higher-highs/higher-lows (or lower-highs/lower-lows) to form.",
        signal_action="none", confidence="low", interval=interval,
    )
