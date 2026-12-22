"""Technical indicators: MACD, 200-week SMA, 1-week Hull Moving Average.

All functions take a daily-OHLCV DataFrame and return either a Series
(aligned to the input index) or a small summary dict.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np
import pandas as pd


# ---------- MACD --------------------------------------------------------------

@dataclass
class MACDResult:
    macd: pd.Series
    signal: pd.Series
    histogram: pd.Series

    def latest(self) -> dict:
        if self.macd.empty:
            return {"macd": None, "signal": None, "histogram": None, "bullish_cross": None}
        last_hist = float(self.histogram.iloc[-1])
        prev_hist = float(self.histogram.iloc[-2]) if len(self.histogram) > 1 else last_hist
        cross = None
        if prev_hist <= 0 and last_hist > 0:
            cross = "bullish"
        elif prev_hist >= 0 and last_hist < 0:
            cross = "bearish"
        return {
            "macd": float(self.macd.iloc[-1]),
            "signal": float(self.signal.iloc[-1]),
            "histogram": last_hist,
            "cross": cross,
        }


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> MACDResult:
    if close.empty:
        empty = pd.Series(dtype=float)
        return MACDResult(empty, empty, empty)
    ema_fast = close.ewm(span=fast, adjust=False).mean()
    ema_slow = close.ewm(span=slow, adjust=False).mean()
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    histogram = macd_line - signal_line
    return MACDResult(macd_line, signal_line, histogram)


# ---------- 200-week SMA ------------------------------------------------------

def sma_200_weekly(daily_close: pd.Series) -> pd.Series:
    """Resample daily close to weekly (Friday-end) and apply 200-period SMA."""
    if daily_close.empty:
        return pd.Series(dtype=float)
    weekly = daily_close.resample("W-FRI").last().dropna()
    return weekly.rolling(window=200, min_periods=50).mean()


# ---------- Hull Moving Average (weekly) --------------------------------------

def _wma(series: pd.Series, period: int) -> pd.Series:
    weights = np.arange(1, period + 1, dtype=float)
    def _calc(window):
        return np.dot(window, weights) / weights.sum()
    return series.rolling(period).apply(_calc, raw=True)


def hma(series: pd.Series, period: int) -> pd.Series:
    """Hull Moving Average: WMA(2*WMA(P/2) - WMA(P), sqrt(P))."""
    if series.empty or period < 2:
        return pd.Series(dtype=float)
    half = max(int(period / 2), 1)
    sqrtp = max(int(round(period ** 0.5)), 1)
    wma_half = _wma(series, half)
    wma_full = _wma(series, period)
    diff = 2 * wma_half - wma_full
    return _wma(diff, sqrtp)


def hma_weekly(daily_close: pd.Series, period: int = 9) -> pd.Series:
    """1-week-bar HMA. Default period 9 is the common HMA setting for swing signals."""
    weekly = daily_close.resample("W-FRI").last().dropna()
    return hma(weekly, period)


# ---------- One-shot summary --------------------------------------------------

@dataclass
class IndicatorSnapshot:
    price: float
    macd: dict
    sma_200w: Optional[float]
    sma_200w_distance_pct: Optional[float]   # (price/sma - 1)
    hma_1w: Optional[float]
    hma_1w_slope: Optional[str]              # 'up' | 'down' | 'flat'
    weekly_close: Optional[float]

    def to_dict(self) -> dict:
        return self.__dict__


def snapshot(history: pd.DataFrame) -> Optional[IndicatorSnapshot]:
    if history.empty:
        return None
    close = history["Close"].astype(float)
    macd_res = macd(close)
    sma200w = sma_200_weekly(close)
    hma1w = hma_weekly(close, period=9)

    last_sma = float(sma200w.dropna().iloc[-1]) if not sma200w.dropna().empty else None
    last_hma = float(hma1w.dropna().iloc[-1]) if not hma1w.dropna().empty else None
    prev_hma = float(hma1w.dropna().iloc[-2]) if len(hma1w.dropna()) > 1 else None
    slope = None
    if last_hma is not None and prev_hma is not None:
        diff = last_hma - prev_hma
        slope = "up" if diff > 0.001 * last_hma else "down" if diff < -0.001 * last_hma else "flat"

    last_price = float(close.iloc[-1])
    weekly = close.resample("W-FRI").last().dropna()
    last_weekly_close = float(weekly.iloc[-1]) if not weekly.empty else None

    return IndicatorSnapshot(
        price=last_price,
        macd=macd_res.latest(),
        sma_200w=last_sma,
        sma_200w_distance_pct=((last_price / last_sma) - 1.0) if last_sma else None,
        hma_1w=last_hma,
        hma_1w_slope=slope,
        weekly_close=last_weekly_close,
    )
