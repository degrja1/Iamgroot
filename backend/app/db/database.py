"""SQLAlchemy database setup."""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import PROJECT_ROOT, settings


class Base(DeclarativeBase):
    pass


def _resolve_sqlite_url(url: str) -> str:
    """For sqlite URLs, resolve relative paths against PROJECT_ROOT and mkdir -p the parent.

    This means the app works regardless of cwd (uvicorn is started from backend/),
    and it auto-creates `data/` on first run so the user never sees this error again.
    """
    if not url.startswith("sqlite:///"):
        return url
    raw_path = url[len("sqlite:///"):]
    p = Path(raw_path)
    if not p.is_absolute():
        p = (PROJECT_ROOT / raw_path).resolve()
    p.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{p}"


_db_url = _resolve_sqlite_url(settings.database_url)

engine = create_engine(
    _db_url,
    connect_args={"check_same_thread": False} if _db_url.startswith("sqlite") else {},
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create tables. Safe to call at startup."""
    # Import models so they register with Base
    from app.db import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
