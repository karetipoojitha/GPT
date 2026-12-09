"""Database setup: SQLAlchemy engine, sessions and base class (SQLite).

Key SQLAlchemy concepts:
  - Engine:       the connection factory for one database (here: a SQLite file)
  - Session:      a unit of work. Load/add objects, then commit() or rollback()
  - Base:         parent class of all ORM models (tables)
  - create_all(): creates any missing tables at startup
"""
from __future__ import annotations

from collections.abc import Iterator
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import DateTime, create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import TypeDecorator

from app.core.config import get_settings


class Base(DeclarativeBase):
    """All ORM models inherit from this."""


class UTCDateTime(TypeDecorator):
    """Store datetimes as UTC and always read them back as timezone-aware UTC.

    SQLite has no timezone support, so without this the API would return
    'naive' times that browsers interpret as local time.
    """

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect):
        if value is not None and value.tzinfo is not None:
            value = value.astimezone(timezone.utc).replace(tzinfo=None)
        return value

    def process_result_value(self, value: datetime | None, dialect):
        return value.replace(tzinfo=timezone.utc) if value is not None else None


_last_now = datetime.min.replace(tzinfo=timezone.utc)
_now_lock = threading.Lock()


def utcnow() -> datetime:
    """The current UTC time, always later than the previous call.

    On Windows the system clock only ticks about every 16 ms, so two quick
    actions (e.g. creating a chat, then sending a message) could get the same
    timestamp and "most recent first" would be ambiguous. Adding a microsecond
    when the clock hasn't moved keeps every timestamp unique and in order.
    """
    global _last_now
    with _now_lock:
        now = datetime.now(timezone.utc)
        if now <= _last_now:
            now = _last_now + timedelta(microseconds=1)
        _last_now = now
        return now


def create_db_engine(url: str) -> Engine:
    if url.startswith("sqlite:///") and not url.startswith("sqlite:///:memory:"):
        # Make sure the folder for the database file exists (e.g. ./data).
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)

    engine = create_engine(
        url,
        # FastAPI runs sync routes in worker threads; each request gets its own
        # Session, so sharing the SQLite connection pool across threads is safe.
        connect_args={"check_same_thread": False} if url.startswith("sqlite") else {},
    )

    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_connection, _):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")    # enforce FK + ON DELETE CASCADE
            cursor.execute("PRAGMA journal_mode=WAL")   # readers don't block the writer
            cursor.close()

    return engine


engine = create_db_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db(bind: Engine | None = None) -> None:
    """Create all tables that don't exist yet."""
    import app.models  # noqa: F401  (registers every model on Base)
    from app.db.migrations import add_missing_columns

    Base.metadata.create_all(bind=bind or engine)
    add_missing_columns(bind or engine)   # new columns on tables that already existed


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one DB session per request, always closed afterwards."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
