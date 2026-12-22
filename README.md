# Wheel Strategy Trading App

A local web app for running the wheel strategy — cash-secured puts and covered calls — with live(ish) market data, Greeks, IV rank, and the same calculations from your `Options Trading Breakdown ToolV2.xlsx`, but streamlined and risk-aware.

## What's in v1

- **Dashboard** — live quote, IV rank, MACD, 200-week SMA, 1-week Hull MA, price + indicator charts.
- **CSP Scanner** — replaces the Excel "Put Option Premium Strategy" sheet. Pick a ticker / expiration / target discount %, get a ranked ladder of strikes with ROI, premium, % below spot, delta, probability of assignment, and stop-loss exit.
- **CC Manager** — replaces "Covered Call Strategy". For a position you already own, scans calls and shows premium, % move before assignment, P&L if called, and total return.
- **Open Positions** — persist your active CSPs / CCs / share lots with live unrealised P&L.
- **Watchlist + Alerts** — tickers you're hunting on. Alerts fire when price crosses thresholds or IV rank goes elevated.

## Architecture (and why)

```
backend/
  app/
    main.py              FastAPI app + static-file mount
    config.py            env-driven settings
    data/
      provider.py        abstract DataProvider (quote, expirations, chain, history)
      yfinance_provider.py   yfinance impl (free, delayed ~15min)
      tastytrade_provider.py stub — implement when you wire your broker
      factory.py             swap providers via DATA_PROVIDER env var
    analysis/
      greeks.py          Black-Scholes Greeks + theoretical price
      iv.py              IV rank/percentile vs 1Y realised-vol proxy
      indicators.py      MACD, 200-week SMA, 1-week Hull MA
      strategies.py      CSP ladder, CC ladder, CC roll comparison
    api/
      stocks.py          /api/stocks/{sym}/{quote,history,indicators}
      options.py         /api/options/{sym}/{expirations,chain,iv-rank}
      strategies.py      /api/strategies/{csp,cc,cc-roll}
      positions.py       /api/positions   (SQLite-backed)
      watchlist.py       /api/watchlist   (SQLite-backed)
    db/                  SQLAlchemy models + session
frontend/
  index.html             single-page app
  static/css/app.css     styling
  static/js/app.js       all UI logic + Chart.js
data/wheel.db            local SQLite store (auto-created)
```

The most important architectural decision: every market-data call goes through the `DataProvider` abstract base class. Today `yfinance` powers it. When you're ready to connect Tastytrade, implement the four methods on `TastytradeProvider`, set `DATA_PROVIDER=tastytrade` in `.env`, and nothing else changes.

## Run it

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp ../.env.example ../.env       # optional — defaults are fine
uvicorn app.main:app --reload --port 8000
```

Then open http://localhost:8000.

## API examples (curl)

```bash
# Live quote
curl http://localhost:8000/api/stocks/AAPL/quote

# Available expirations
curl http://localhost:8000/api/options/AAPL/expirations

# CSP scanner — $10k, 8% below spot
curl "http://localhost:8000/api/strategies/csp/AAPL?expiration=2026-06-19&investment=10000&target_discount_pct=0.08"

# CC manager — 100 shares of RKLB @ $20 cost basis
curl "http://localhost:8000/api/strategies/cc/RKLB?expiration=2026-06-19&shares_owned=100&cost_basis=20"

# Indicators (MACD, 200WMA, 1W HMA)
curl http://localhost:8000/api/stocks/AAPL/indicators
```

Auto-generated API docs: http://localhost:8000/docs

## Caveats (read these)

1. **yfinance is delayed ~15 minutes** and the chain quality is variable. Fine to build with; swap before trading real size.
2. **IV rank uses a realised-volatility proxy** (rolling 30d stdev of log returns) because yfinance doesn't expose IV history. It correlates well with regime but isn't a real IV history. The Tastytrade adapter should override this with their IV time series.
3. **Greeks are computed locally** via Black-Scholes with risk-free rate from `.env` (default 4.25%). Vanilla, no dividend yield — fine for short-dated US single names; revisit for high-yield names.
4. **Probability of assignment** is N(-d2) for puts / N(d2) for calls — risk-neutral, not real-world. Useful for relative ranking, not absolute forecasts.
5. **No brokerage execution yet** — by design. The data layer is built for swap; execution will be added once Tastytrade auth is wired.

## Roadmap

- [ ] Tastytrade auth + quote/chain/order endpoints
- [ ] Real IV history (replace realised-vol proxy)
- [ ] Wheel cycle P&L (link CSP → assigned shares → CC → close into one trade history)
- [ ] Backtest mode for strike-selection rules
- [ ] Notifications (email / Mac notification) on alert hit
