"""Stock & indicator routes."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.analysis.indicators import macd, sma_200_weekly, hma_weekly, snapshot
from app.analysis.smart_money import compute_smart_money_zone
from app.data.factory import get_provider

router = APIRouter(prefix="/api/stocks", tags=["stocks"])


@router.get("/{symbol}/quote")
def get_quote(symbol: str):
    provider = get_provider()
    try:
        q = provider.quote(symbol)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Quote fetch failed: {e}")
    return {
        "symbol": q.symbol,
        "name": q.name,
        "price": q.price,
        "previous_close": q.previous_close,
        "change": q.change,
        "change_pct": q.change_pct,
        "bid": q.bid,
        "ask": q.ask,
        "volume": q.volume,
        "avg_volume": q.avg_volume,
        "market_cap": q.market_cap,
        "beta": q.beta,
        "currency": q.currency,
        "timestamp": q.timestamp.isoformat(),
        "provider": provider.name,
    }


@router.get("/{symbol}/history")
def get_history(
    symbol: str,
    period: str = Query("2y", description="yfinance period: 1mo,3mo,6mo,1y,2y,5y,10y,max"),
    interval: str = Query("1d", description="1d,1wk,1mo"),
):
    provider = get_provider()
    try:
        df = provider.history(symbol, period=period, interval=interval)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"History fetch failed: {e}")
    if df.empty:
        return {"symbol": symbol.upper(), "candles": []}
    candles = [
        {
            "date": idx.strftime("%Y-%m-%d"),
            "open": float(row["Open"]),
            "high": float(row["High"]),
            "low": float(row["Low"]),
            "close": float(row["Close"]),
            "volume": int(row["Volume"]) if row["Volume"] == row["Volume"] else None,
        }
        for idx, row in df.iterrows()
    ]
    return {"symbol": symbol.upper(), "candles": candles}


def _fetch_with_interval(provider, symbol: str, interval: str, period: str):
    """Pull OHLCV at the requested interval. 'Yearly' resamples from monthly."""
    if interval == "1y":
        df = provider.history(symbol, period="max", interval="1mo")
        if df.empty:
            return df
        df = (
            df.resample("YE")
              .agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"})
              .dropna()
        )
        return df
    return provider.history(symbol, period=period, interval=interval)


@router.get("/{symbol}/indicators")
def get_indicators(
    symbol: str,
    period: str = Query("5y"),
    interval: str = Query("1d", description="Bar interval: 1d, 1wk, 1mo, 1y"),
):
    """OHLC bars + MACD (on chosen interval) + 200WMA + 1W HMA (always from daily)."""
    provider = get_provider()

    # Daily data is the stable base for the 200-week SMA and 1-week HMA overlays —
    # we always compute those from daily and resample to weekly inside the helper.
    daily = provider.history(symbol, period="5y", interval="1d")
    snap = snapshot(daily)
    if snap is None:
        raise HTTPException(status_code=404, detail="Insufficient history")

    sma200w = sma_200_weekly(daily["Close"])
    hma1w = hma_weekly(daily["Close"], period=9)

    # Bars at the chosen interval — these drive the candles and interval-aware MACD.
    df = _fetch_with_interval(provider, symbol, interval, period)
    if df.empty:
        raise HTTPException(status_code=404, detail=f"No {interval} bars for this symbol")

    close = df["Close"].astype(float)
    macd_res = macd(close)

    return {
        "symbol": symbol.upper(),
        "interval": interval,
        "snapshot": snap.to_dict(),
        "series": {
            "dates": [d.strftime("%Y-%m-%d") for d in df.index],
            "open": df["Open"].astype(float).tolist(),
            "high": df["High"].astype(float).tolist(),
            "low": df["Low"].astype(float).tolist(),
            "close": close.tolist(),
            "volume": df["Volume"].where(df["Volume"].notna(), None).tolist(),
            "macd": macd_res.macd.fillna(0).tolist(),
            "signal": macd_res.signal.fillna(0).tolist(),
            "histogram": macd_res.histogram.fillna(0).tolist(),
            "sma_200w_dates": [d.strftime("%Y-%m-%d") for d in sma200w.index],
            "sma_200w": sma200w.where(sma200w.notna(), None).tolist(),
            "hma_1w_dates": [d.strftime("%Y-%m-%d") for d in hma1w.index],
            "hma_1w": hma1w.where(hma1w.notna(), None).tolist(),
        },
    }


@router.get("/{symbol}/smart-money-zone")
def get_smart_money_zone(
    symbol: str,
    interval: str = Query("1d", description="1d (daily swings) or 1wk (weekly swings)"),
    period: str = Query("2y", description="Lookback period for finding swings"),
    lookback: int = Query(5, ge=2, le=20, description="Bars on each side of a pivot"),
):
    """DiCarlo Smart Money Zones — trend + Fib retracement + wheel-strategy signal.

    Returns the full state for the dashboard card plus arrays to overlay on the
    price chart (swing points, Fib levels, zone band).
    """
    provider = get_provider()
    try:
        df = provider.history(symbol, period=period, interval=interval)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"History fetch failed: {e}")
    if df.empty:
        raise HTTPException(status_code=404, detail="No history available")

    smz = compute_smart_money_zone(df, lookback=lookback, interval=interval)
    return {"symbol": symbol.upper(), **smz.to_dict()}
