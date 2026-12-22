"""FastAPI application entrypoint.

Run from project root:
    cd backend && uvicorn app.main:app --reload --port 8000

Then browse to http://localhost:8000
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import options, positions, settings as settings_api, stocks, strategies, watchlist
from app.config import settings
from app.db.database import init_db

PROJECT_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = PROJECT_ROOT / "frontend"


def _clean(o: Any) -> Any:
    """Recursively replace NaN / +Inf / -Inf with None so the JSON encoder
    doesn't choke on them. Strict JSON has no representation for these values,
    and some tickers (short history, illiquid options) produce them during
    indicator + Greeks computations."""
    if isinstance(o, float):
        if not math.isfinite(o):
            return None
        return o
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o


class SafeJSONResponse(JSONResponse):
    """JSON response that sanitises non-finite floats to null."""

    def render(self, content: Any) -> bytes:
        return json.dumps(
            _clean(content),
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
            default=str,
        ).encode("utf-8")


app = FastAPI(
    title="Wheel Strategy Trading App",
    version="0.1.0",
    description="Track wheel-strategy positions and find risk-weighted entries/exits.",
    default_response_class=SafeJSONResponse,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(stocks.router)
app.include_router(options.router)
app.include_router(strategies.router)
app.include_router(positions.router)
app.include_router(watchlist.router)
app.include_router(settings_api.router)


@app.on_event("startup")
def _startup():
    init_db()


@app.get("/api/health")
def health():
    return {"status": "ok", "provider": settings.data_provider}


# Dev mode: disable browser caching for the frontend so edits land on reload
# without needing hard-refresh gymnastics. Flip to a short max-age for production.
@app.middleware("http")
async def _no_cache_frontend(request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


# Serve frontend (single-page app)
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR / "static"), name="static")

    @app.get("/")
    def index():
        return FileResponse(FRONTEND_DIR / "index.html")
