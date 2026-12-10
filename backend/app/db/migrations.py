"""Tiny schema migrations for SQLite.

`create_all()` creates missing *tables*, but never adds a *column* to a table that
already exists. When a feature needs a new column on an existing table, it is added
here at startup, only if it's missing, so running this again is harmless.

(Bigger projects use a migration tool such as Alembic; for a few columns this is enough.)
"""
from __future__ import annotations

import logging

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)

# (table, column, SQL type and constraints[, create an index?]). Big text/JSON columns
# that are never searched on skip the index.
COLUMNS = [
    ("chat_sessions", "user_id", "INTEGER REFERENCES users(id) ON DELETE CASCADE"),
    ("messages", "support_type", "VARCHAR(16)"),
    ("users", "checkin_time", "VARCHAR(5)"),
    ("users", "last_checkin_date", "VARCHAR(10)"),
    ("messages", "context", "JSON", False),
    ("users", "followups_enabled", "BOOLEAN NOT NULL DEFAULT 1", False),
    ("messages", "important_at", "DATETIME"),
]


def add_missing_columns(engine: Engine) -> list[str]:
    added = []
    inspector = inspect(engine)
    with engine.begin() as conn:
        for table, column, ddl, *options in COLUMNS:
            existing = {c["name"] for c in inspector.get_columns(table)}
            if column not in existing:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
                if not options or options[0]:
                    conn.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{table}_{column} ON {table} ({column})"))
                added.append(f"{table}.{column}")
                logger.info("Database migration: added column %s.%s", table, column)
    return added
