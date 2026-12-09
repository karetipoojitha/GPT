"""Schemas for feedback and the LLM monitoring page (Phase 7)."""
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


# ---------- feedback ----------
class FeedbackIn(BaseModel):
    rating: Literal[1, -1] = Field(description="1 = 👍, -1 = 👎")
    comment: str | None = Field(default=None, max_length=1000)

    @field_validator("comment")
    @classmethod
    def clean_comment(cls, value: str | None) -> str | None:
        value = (value or "").strip()
        return value or None


class FeedbackOut(BaseModel):
    message_id: int
    rating: int | None
    comment: str | None = None


# ---------- AI evaluation ----------
class EvaluationRunOut(BaseModel):
    evaluated: int
    failed: int
    remaining: int = Field(description="Replies still without an AI score")
    error: str | None = None


# ---------- monitoring summary ----------
class CallStats(BaseModel):
    total: int
    ok: int
    errors: int
    error_rate: float | None
    avg_latency_ms: int | None
    p50_latency_ms: int | None
    p95_latency_ms: int | None = Field(description="95% of replies were faster than this")
    total_tokens: int
    prompt_tokens: int
    completion_tokens: int
    avg_tokens_per_reply: int | None
    judge_calls: int
    judge_tokens: int
    vision_calls: int = 0      # pictures read by the vision model (images, PDFs without text)
    vision_tokens: int = 0
    speech_calls: int = 0      # voice messages turned into text
    insight_calls: int = 0     # weekly mood reflections written
    insight_tokens: int = 0


class Comment(BaseModel):
    message_id: int
    session_id: str
    rating: int
    comment: str
    at: datetime


class FeedbackStats(BaseModel):
    up: int
    down: int
    satisfaction: float | None = Field(description="👍 / (👍 + 👎)")
    rated_share: float | None = Field(description="Share of replies that got any feedback")
    recent_comments: list[Comment]


class CheckStat(BaseModel):
    key: str
    label: str
    failed: int
    pass_rate: float | None


class QualityStats(BaseModel):
    replies: int
    avg_auto_score: float | None
    checks: list[CheckStat]
    judged: int
    pending_judge: int = Field(description="All replies (any date) still without an AI score")
    avg_helpfulness: float | None
    avg_tone_match: float | None


class SupportStats(BaseModel):
    """Mood check-ins and safety cards. Counts only: which chats they were in is not shown."""
    check_ins: int = Field(description="Replies that gently checked in after a low-mood streak")
    crisis: int = Field(description="Replies that showed helpline numbers")


class ErrorType(BaseModel):
    error_type: str
    count: int
    last_at: datetime


class DayStats(BaseModel):
    date: date
    calls: int = 0
    errors: int = 0
    avg_latency_ms: int | None = None
    p95_latency_ms: int | None = None
    tokens: int = 0


class EmotionStats(BaseModel):
    emotion: str
    replies: int
    avg_latency_ms: int | None
    up: int
    down: int
    satisfaction: float | None
    avg_helpfulness: float | None
    avg_tone_match: float | None


class RecentReply(BaseModel):
    message_id: int
    session_id: str
    created_at: datetime
    emotion: str | None
    preview: str
    latency_ms: int | None
    total_tokens: int | None
    rating: int | None
    auto_score: float | None
    failed_checks: list[str]
    helpfulness: int | None
    tone_match: int | None
    judge_reason: str | None


class MonitoringSummary(BaseModel):
    days: int | None
    start: date | None
    end: date
    calls: CallStats
    feedback: FeedbackStats
    quality: QualityStats
    support: SupportStats
    errors_by_type: list[ErrorType]
    daily: list[DayStats]
    by_emotion: list[EmotionStats]
    recent: list[RecentReply]
