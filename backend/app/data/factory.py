"""Provider factory — returns the active DataProvider based on settings."""
from __future__ import annotations

from functools import lru_cache

from app.config import settings
from app.data.provider import DataProvider


@lru_cache(maxsize=1)
def get_provider() -> DataProvider:
    name = settings.data_provider
    if name == "yfinance":
        from app.data.yfinance_provider import YFinanceProvider
        return YFinanceProvider()
    if name == "tastytrade":
        from app.data.tastytrade_provider import TastytradeProvider
        return TastytradeProvider()
    raise ValueError(f"Unknown DATA_PROVIDER: {name!r}")
