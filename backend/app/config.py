"""Application configuration loaded from environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Load .env file from project root if present
PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    data_provider: str = os.getenv("DATA_PROVIDER", "yfinance").lower()
    risk_free_rate: float = float(os.getenv("RISK_FREE_RATE", "0.0425"))
    database_url: str = os.getenv("DATABASE_URL", f"sqlite:///{PROJECT_ROOT}/data/wheel.db")

    # Tastytrade (future)
    tastytrade_username: str = os.getenv("TASTYTRADE_USERNAME", "")
    tastytrade_password: str = os.getenv("TASTYTRADE_PASSWORD", "")
    tastytrade_remember_token: str = os.getenv("TASTYTRADE_REMEMBER_TOKEN", "")
    tastytrade_use_production: bool = os.getenv("TASTYTRADE_USE_PRODUCTION", "true").lower() == "true"


settings = Settings()
