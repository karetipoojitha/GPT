"""ORM models for accounts and login sessions.

    users          one row per account. The first account is the admin.
    auth_sessions  one row per logged-in browser. The browser keeps a random key in a
                   cookie; only a SHA-256 hash of that key is stored here, so someone
                   who reads the database can't use it to log in.

users 1 ──< many chat_sessions   (each chat belongs to one user)
users 1 ──< many auth_sessions
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base, UTCDateTime, utcnow


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # Stored in lowercase, so "Priya" and "priya" are the same account.
    username: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    # "scrypt$<n>$<r>$<p>$<salt>$<hash>": never the password itself (see app/core/security.py).
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # Daily mood check-in: the user's chosen local time ("21:00"), or None when it's off,
    # and the local date ("2026-12-09") of the last check-in, so there's one per day.
    checkin_time: Mapped[str | None] = mapped_column(String(5))
    last_checkin_date: Mapped[str | None] = mapped_column(String(10))
    # After a hard day, open the next day with a gentle follow-up (on unless turned off).
    followups_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")

    auth_sessions: Mapped[list[AuthSession]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, index=True)

    user: Mapped[User] = relationship(back_populates="auth_sessions")
