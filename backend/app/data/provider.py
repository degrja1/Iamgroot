"""Abstract data provider interface.

All concrete providers (yfinance, Tastytrade, IBKR, Polygon, ...) implement
this protocol. Code in api/ and services/ should depend on DataProvider only,
never on a specific implementation.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional

import pandas as pd


@dataclass
class Quote:
    symbol: str
    price: float
    previous_close: Optional[float] = None
    bid: Optional[float] = None
    ask: Optional[float] = None
    volume: Optional[int] = None
    avg_volume: Optional[int] = None
    market_cap: Optional[float] = None
    beta: Optional[float] = None
    name: Optional[str] = None
    currency: Optional[str] = None
    timestamp: datetime = field(default_factory=datetime.utcnow)

    @property
    def change(self) -> Optional[float]:
        if self.previous_close is None:
            return None
        return self.price - self.previous_close

    @property
    def change_pct(self) -> Optional[float]:
        if self.previous_close in (None, 0):
            return None
        return (self.price - self.previous_close) / self.previous_close


@dataclass
class OptionContract:
    symbol: str               # underlying
    contract_symbol: str      # e.g. AAPL250620P00170000
    option_type: str          # 'call' or 'put'
    strike: float
    expiration: date
    bid: Optional[float]
    ask: Optional[float]
    last: Optional[float]
    volume: Optional[int]
    open_interest: Optional[int]
    implied_volatility: Optional[float]   # decimal e.g. 0.42 = 42%
    in_the_money: Optional[bool]

    @property
    def mid(self) -> Optional[float]:
        if self.bid is None or self.ask is None:
            return self.last
        return (self.bid + self.ask) / 2


@dataclass
class OptionsChain:
    symbol: str
    expiration: date
    underlying_price: float
    calls: list[OptionContract]
    puts: list[OptionContract]
    fetched_at: datetime = field(default_factory=datetime.utcnow)


class DataProvider(ABC):
    """Read-only market-data interface.

    Implementations are responsible for caching/rate-limiting internally.
    All times are UTC; all dates are exchange-local (US/Eastern for US equities).
    """

    name: str = "abstract"

    @abstractmethod
    def quote(self, symbol: str) -> Quote: ...

    @abstractmethod
    def expirations(self, symbol: str) -> list[date]:
        """Available option expirations for the underlying, ascending."""

    @abstractmethod
    def options_chain(self, symbol: str, expiration: date) -> OptionsChain:
        """Full chain (calls + puts) for one expiration."""

    @abstractmethod
    def history(
        self,
        symbol: str,
        period: str = "1y",
        interval: str = "1d",
    ) -> pd.DataFrame:
        """OHLCV history. DataFrame indexed by date with columns: Open, High, Low, Close, Volume."""
