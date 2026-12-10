"""ORM models: the database tables.

chat_sessions 1 ──< many messages

Each user message stores its detected mood (for the Phase 6 dashboard).
Each assistant message stores LLM metrics, and can have feedback and an
evaluation (Phase 7, see monitoring.py).
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import JSON, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base, UTCDateTime, utcnow

DEFAULT_TITLE = "New chat"
# support_type of the greeting that starts a daily mood check-in chat (a fixed text, not an AI reply).
DAILY_CHECKIN = "daily_checkin"
FOLLOW_UP = "follow_up"                     # opener after a hard day (written by the AI)
PROACTIVE = (DAILY_CHECKIN, FOLLOW_UP)      # chats MoodGPT starts itself: not replies to grade


class ChatSession(Base):
    __tablename__ = "chat_sessions"

    # Random UUIDs: IDs can't be guessed by counting (1, 2, 3, ...).
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    title: Mapped[str] = mapped_column(String(200), default=DEFAULT_TITLE)
    # The owner. NULL only for chats saved before login existed (they go to the first admin).
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)

    messages: Mapped[list[Message]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",       # deleting a session deletes its messages
        order_by="Message.id",
    )


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (Index("ix_messages_session_id_id", "session_id", "id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(16))          # "user" | "assistant"
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)

    # ---- mood (user messages only) ----
    sentiment: Mapped[str | None] = mapped_column(String(16))
    sentiment_confidence: Mapped[float | None] = mapped_column(Float)
    sentiment_scores: Mapped[dict | None] = mapped_column(JSON)
    emotion: Mapped[str | None] = mapped_column(String(16), index=True)
    emotion_confidence: Mapped[float | None] = mapped_column(Float)
    emotion_scores: Mapped[dict | None] = mapped_column(JSON)
    top_raw_emotions: Mapped[list | None] = mapped_column(JSON)
    # What was read from the links in this message (link_reader.LinkContent dicts), so
    # follow-up questions can use it and the UI can list the sources.
    context: Mapped[list | None] = mapped_column(JSON)
    # When the user marked this message as important (⭐), or None. Any message, either role.
    important_at: Mapped[datetime | None] = mapped_column(UTCDateTime, index=True)

    # ---- LLM metrics (assistant messages only) ----
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)
    total_tokens: Mapped[int | None] = mapped_column(Integer)
    model: Mapped[str | None] = mapped_column(String(100))
    # Extra support given in this reply: "check_in" | "crisis" | None (support_service.py)
    support_type: Mapped[str | None] = mapped_column(String(16))

    session: Mapped[ChatSession] = relationship(back_populates="messages")

    # ---- Phase 7: feedback and quality (assistant messages only) ----
    # cascade: deleting a message (or its whole chat) deletes these too.
    feedback: Mapped[Feedback | None] = relationship(  # noqa: F821
        back_populates="message", cascade="all, delete-orphan", uselist=False
    )
    evaluation: Mapped[Evaluation | None] = relationship(  # noqa: F821
        back_populates="message", cascade="all, delete-orphan", uselist=False
    )

    @property
    def important(self) -> bool:
        """True if the user starred this message. Read by MessageOut."""
        return self.important_at is not None

    @property
    def rating(self) -> int | None:
        """The user's 👍 (+1) / 👎 (-1) on this reply, or None. Read by MessageOut."""
        return self.feedback.rating if self.feedback else None
