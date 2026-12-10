"""ORM models for LLM monitoring and evaluation (Phase 7).

    llm_calls     one row per LLM request, successful or failed (the "call log")
    feedback      the user's 👍 / 👎 on an assistant reply (at most one per reply)
    evaluations   quality scores for an assistant reply (at most one per reply):
                    - automatic rule checks, run on every reply for free
                    - AI judge scores, filled in later when you click "Run AI evaluation"

These are new tables, so `create_all()` adds them to an existing database
without touching the chat data.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base, UTCDateTime, utcnow


class LLMCall(Base):
    __tablename__ = "llm_calls"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    kind: Mapped[str] = mapped_column(String(16), default="chat")      # "chat" | "judge" | "vision" | "speech" | "insight" | "followup"
    status: Mapped[str] = mapped_column(String(16))                    # "ok" | "error"

    # Plain column, no foreign key: the call log keeps its history even after a chat is deleted.
    session_id: Mapped[str | None] = mapped_column(String(36))
    # The reply this call produced. Set to NULL automatically if that message is deleted.
    message_id: Mapped[int | None] = mapped_column(ForeignKey("messages.id", ondelete="SET NULL"), index=True)
    emotion: Mapped[str | None] = mapped_column(String(16))           # the user's mood for this call

    model: Mapped[str | None] = mapped_column(String(100))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)
    total_tokens: Mapped[int | None] = mapped_column(Integer)
    finish_reason: Mapped[str | None] = mapped_column(String(32))     # "stop", or "length" if cut off

    # Errors: a short type name and the HTTP status we returned. Never the raw
    # error text, which can contain request details.
    error_type: Mapped[str | None] = mapped_column(String(64))
    http_status: Mapped[int | None] = mapped_column(Integer)

    # One-way link, so a new call can point at a reply before the reply has an id.
    message: Mapped["Message | None"] = relationship()  # noqa: F821


class Feedback(Base):
    __tablename__ = "feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    message_id: Mapped[int] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    rating: Mapped[int] = mapped_column(Integer)                      # +1 = 👍, -1 = 👎
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)

    message: Mapped["Message"] = relationship(back_populates="feedback")  # noqa: F821


class Evaluation(Base):
    __tablename__ = "evaluations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    message_id: Mapped[int] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), unique=True, nullable=False
    )

    # ---- automatic rule checks (every reply) ----
    # {"no_code": true, "not_truncated": true, ...}: true = the check passed
    checks: Mapped[dict] = mapped_column(JSON, default=dict)
    auto_score: Mapped[float] = mapped_column(Float)                  # 0-100: share of checks passed
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    # ---- AI judge (on demand) ----
    helpfulness: Mapped[int | None] = mapped_column(Integer)          # 1-5
    tone_match: Mapped[int | None] = mapped_column(Integer)           # 1-5
    judge_reason: Mapped[str | None] = mapped_column(Text)
    judge_model: Mapped[str | None] = mapped_column(String(100))
    judged_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    message: Mapped["Message"] = relationship(back_populates="evaluation")  # noqa: F821
