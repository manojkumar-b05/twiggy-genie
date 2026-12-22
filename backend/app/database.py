"""Database engine and session management.

PostgreSQL is the primary database. When DATABASE_URL is empty (or a
PostgreSQL connection cannot be opened in a development environment), the app
falls back to SQLite so local work needs no database server. The schema uses
only portable SQLAlchemy types, so business logic is identical on both.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from .config import settings
from .models import Base

logger = logging.getLogger("twiggy.database")

ACTIVE_DATABASE_URL: str = ""
FALLBACK_ACTIVE: bool = False


def _normalize_postgres_url(url: str) -> str:
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def _sqlite_path_from_url(url: str) -> Path | None:
    if url.startswith("sqlite:///") and ":memory:" not in url:
        raw = url[len("sqlite:///") :]
        return Path(raw)
    return None


def _make_sqlite_engine(path: str | Path) -> Engine:
    url = path if isinstance(path, str) and path.startswith("sqlite") else f"sqlite:///{path}"
    file_path = _sqlite_path_from_url(url)
    if file_path is not None:
        file_path.parent.mkdir(parents=True, exist_ok=True)
    eng = create_engine(
        url,
        connect_args={"check_same_thread": False, "timeout": 30},
        pool_pre_ping=True,
        future=True,
    )

    @event.listens_for(eng, "connect")
    def _sqlite_pragmas(dbapi_conn, _record) -> None:  # pragma: no cover - driver hook
        # Let SQLAlchemy control BEGIN/COMMIT so we can take the write lock up
        # front (BEGIN IMMEDIATE). This serialises check-then-write sequences
        # such as place_order and prevents double order creation.
        dbapi_conn.isolation_level = None
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA busy_timeout=30000")
        if ":memory:" not in url:
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
        cur.close()

    @event.listens_for(eng, "begin")
    def _sqlite_begin(conn) -> None:  # pragma: no cover - driver hook
        conn.exec_driver_sql("BEGIN IMMEDIATE")

    return eng


def build_engine() -> tuple[Engine, str, bool]:
    """Create the engine. Returns (engine, url, fallback_active)."""
    configured = (settings.database_url or "").strip()
    if configured:
        if configured.startswith(("postgres://", "postgresql://", "postgresql+")):
            pg_url = _normalize_postgres_url(configured)
            try:
                eng = create_engine(pg_url, pool_pre_ping=True, future=True)
                with eng.connect() as conn:
                    conn.execute(text("SELECT 1"))
                return eng, pg_url, False
            except Exception as exc:  # pragma: no cover - needs a broken DB
                if settings.env.lower() in ("production", "prod"):
                    raise
                logger.warning(
                    "PostgreSQL is not reachable (%s). Falling back to SQLite for local development.",
                    type(exc).__name__,
                )
        elif configured.startswith("sqlite"):
            return _make_sqlite_engine(configured), configured, False
        else:
            raise RuntimeError(f"Unsupported DATABASE_URL scheme: {configured.split(':', 1)[0]}")
    sqlite_url = f"sqlite:///{settings.sqlite_path}"
    return _make_sqlite_engine(sqlite_url), sqlite_url, True


engine, ACTIVE_DATABASE_URL, FALLBACK_ACTIVE = build_engine()
IS_SQLITE = engine.dialect.name == "sqlite"

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


def init_db() -> None:
    """Create all tables. Safe to run repeatedly (repeatable schema setup)."""
    Base.metadata.create_all(bind=engine)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def database_dialect() -> str:
    return engine.dialect.name
