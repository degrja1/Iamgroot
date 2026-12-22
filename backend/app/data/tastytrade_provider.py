"""Tastytrade DataProvider stub.

This is a placeholder for the future. When you're ready to connect, the
official `tastytrade` Python SDK (https://github.com/tastyware/tastytrade)
exposes session auth, quote streamer, and option-chain endpoints. Wire those
into the four DataProvider methods and flip DATA_PROVIDER=tastytrade in .env.

Implementation sketch (do not enable until creds are set):

    from tastytrade import Session
    from tastytrade.instruments import Option, get_option_chain
    from tastytrade.market_data import get_market_data

    class TastytradeProvider(DataProvider):
        name = "tastytrade"
        def __init__(self):
            self.session = Session(
                settings.tastytrade_username,
                settings.tastytrade_password,
                is_test=not settings.tastytrade_use_production,
            )
        def quote(self, symbol): ...
        def expirations(self, symbol): ...
        def options_chain(self, symbol, expiration): ...
        def history(self, symbol, period, interval): ...

Until then, calling get_provider() with DATA_PROVIDER=tastytrade raises so
you don't accidentally hit unimplemented endpoints.
"""
from __future__ import annotations

from app.data.provider import DataProvider


class TastytradeProvider(DataProvider):
    name = "tastytrade"

    def __init__(self):  # pragma: no cover
        raise NotImplementedError(
            "TastytradeProvider is a stub. Install the `tastytrade` SDK, fill in "
            "credentials in .env, and implement the four DataProvider methods."
        )

    def quote(self, symbol):  # pragma: no cover
        raise NotImplementedError

    def expirations(self, symbol):  # pragma: no cover
        raise NotImplementedError

    def options_chain(self, symbol, expiration):  # pragma: no cover
        raise NotImplementedError

    def history(self, symbol, period="1y", interval="1d"):  # pragma: no cover
        raise NotImplementedError
