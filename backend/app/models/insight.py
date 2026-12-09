"""Weekly mood reflections, written by the LLM from the user's last 7 days of messages.

A new table, so `create_all()` adds it to an existing database without touching
anything else. One row per user per day at most (writing again replaces it).
"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import JSON, Date, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base, UTCDateTime, utcnow


class MoodInsight(Base):
    __tablename__ = "mood_insights"
    __table_args__ = (UniqueConstraint("user_id", "period_end"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)        # the user's local "today" when written
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    message_count: Mapped[int] = mapped_column(Integer)   # messages it was written from
    model: Mapped[str | None] = mapped_column(String(100))

    summary: Mapped[str] = mapped_column(Text)
    themes: Mapped[list] = mapped_column(JSON, default=list)      # what came up most
    lifts: Mapped[list] = mapped_column(JSON, default=list)       # what seemed to help
    suggestion: Mapped[str] = mapped_column(Text, default="")
