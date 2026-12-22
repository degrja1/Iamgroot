"""yfinance implementation of DataProvider.

Free, ~15min delayed for US equities. Good enough to build and validate the
foundation; swap for a paid/realtime provider via the DataProvider interface.
"""
from __future__ import annotations

import math
import time
from datetime import date, datetime
from functools import lru_cache
from typing import Optional

import pandas as pd
import yfinance as yf

from app.data.provider import (
    DataProvider,
    OptionContract,
    OptionsChain,
    Quote,
)


def _f(v) -> Optional[float]:
    """Safe float coerce — return None for NaN / None / empty strings."""
    if v is None:
        return None
    try:
        f = float(v)
        if math.isnan(f) or math.isinf(f):
            return None
        return f
    except (TypeError, ValueError):
        return None


def _i(v) -> Optional[int]:
    f = _f(v)
    return int(f) if f is not None else None


class YFinanceProvider(DataProvider):
    name = "yfinance"

    # ---- internal helpers -------------------------------------------------

    @staticmethod
    @lru_cache(maxsize=256)
    def _ticker(symbol: str) -> yf.Ticker:
        return yf.Ticker(symbol.upper())

    # Cache fast_info / info briefly to avoid hammering yahoo on bursty UI calls.
    _quote_cache: dict[str, tuple[float, Quote]] = {}
    _QUOTE_TTL_SEC = 15

    # ---- DataProvider API -------------------------------------------------

    def quote(self, symbol: str) -> Quote:
        symbol = symbol.upper()
        now = time.time()
        cached = self._quote_cache.get(symbol)
        if cached and (now - cached[0]) < self._QUOTE_TTL_SEC:
            return cached[1]

        t = self._ticker(symbol)
        fi = getattr(t, "fast_info", None) or {}

        price = _f(fi.get("last_price") if isinstance(fi, dict) else getattr(fi, "last_price", None))
        prev_close = _f(fi.get("previous_close") if isinstance(fi, dict) else getattr(fi, "previous_close", None))

        # fast_info doesn't always have beta / market cap reliably — fall back to .info sparingly
        beta = None
        market_cap = None
        avg_volume = None
        name = None
        currency = None
        try:
            info = t.info or {}
            beta = _f(info.get("beta"))
            market_cap = _f(info.get("marketCap"))
            avg_volume = _i(info.get("averageVolume") or info.get("averageDailyVolume10Day"))
            name = info.get("shortName") or info.get("longName")
            currency = info.get("currency")
        except Exception:
            pass  # .info is flaky; we just degrade silently

        if price is None:
            # last resort: pull a 1d/1m bar
            try:
                hist = t.history(period="1d", interval="1m")
                if not hist.empty:
                    price = float(hist["Close"].iloc[-1])
            except Exception:
                pass

        q = Quote(
            symbol=symbol,
            price=price or 0.0,
            previous_close=prev_close,
            bid=_f(fi.get("bid") if isinstance(fi, dict) else getattr(fi, "bid", None)),
            ask=_f(fi.get("ask") if isinstance(fi, dict) else getattr(fi, "ask", None)),
            volume=_i(fi.get("last_volume") if isinstance(fi, dict) else getattr(fi, "last_volume", None)),
            avg_volume=avg_volume,
            market_cap=market_cap,
            beta=beta,
            name=name,
            currency=currency,
        )
        self._quote_cache[symbol] = (now, q)
        return q

    def expirations(self, symbol: str) -> list[date]:
        t = self._ticker(symbol)
        try:
            exps = t.options or []
        except Exception:
            return []
        out: list[date] = []
        for s in exps:
            try:
                out.append(datetime.strptime(s, "%Y-%m-%d").date())
            except ValueError:
                continue
        return sorted(out)

    def options_chain(self, symbol: str, expiration: date) -> OptionsChain:
        symbol = symbol.upper()
        t = self._ticker(symbol)
        exp_str = expiration.strftime("%Y-%m-%d")
        chain = t.option_chain(exp_str)
        underlying_price = self.quote(symbol).price

        def _rows_to_contracts(df: pd.DataFrame, opt_type: str) -> list[OptionContract]:
            out: list[OptionContract] = []
            if df is None or df.empty:
                return out
            for _, r in df.iterrows():
                out.append(
                    OptionContract(
                        symbol=symbol,
                        contract_symbol=str(r.get("contractSymbol", "")),
                        option_type=opt_type,
                        strike=_f(r.get("strike")) or 0.0,
                        expiration=expiration,
                        bid=_f(r.get("bid")),
                        ask=_f(r.get("ask")),
                        last=_f(r.get("lastPrice")),
                        volume=_i(r.get("volume")),
                        open_interest=_i(r.get("openInterest")),
                        implied_volatility=_f(r.get("impliedVolatility")),
                        in_the_money=bool(r.get("inTheMoney")) if r.get("inTheMoney") is not None else None,
                    )
                )
            return out

        return OptionsChain(
            symbol=symbol,
            expiration=expiration,
            underlying_price=underlying_price,
            calls=_rows_to_contracts(chain.calls, "call"),
            puts=_rows_to_contracts(chain.puts, "put"),
        )

    def history(
        self,
        symbol: str,
        period: str = "1y",
        interval: str = "1d",
    ) -> pd.DataFrame:
        t = self._ticker(symbol)
        df = t.history(period=period, interval=interval, auto_adjust=False)
        if df.empty:
            return df
        # Normalize index to date (no tz) for daily/weekly data
        if interval in ("1d", "1wk", "1mo"):
            df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
        return df[["Open", "High", "Low", "Close", "Volume"]]
