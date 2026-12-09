"""Schemas for the mood analytics dashboard (GET /api/dashboard)."""
from datetime import date, datetime

from pydantic import BaseModel, Field


class DayMood(BaseModel):
    """How many messages of each sentiment were sent on one day."""

    date: date
    positive: int = 0
    neutral: int = 0
    negative: int = 0
    total: int = 0
    mood_score: float | None = Field(None, description="-1 (all negative) to +1 (all positive)")


class SessionMood(BaseModel):
    """Mood summary for one chat."""

    id: str
    title: str
    messages: int
    top_emotion: str
    mood_score: float
    last_message_at: datetime


class MoodBucket(BaseModel):
    """Mood of the messages in one group (a weekday, or a time of day)."""

    label: str
    messages: int
    mood_score: float | None


class DashboardSummary(BaseModel):
    days: int | None = Field(None, description="Length of the period; null = all time")
    start: date | None = Field(None, description="First day shown (local date); null when there is no data")
    end: date

    total_messages: int = Field(description="User messages with a detected mood in the period")
    total_sessions: int
    mood_score: float | None
    previous_mood_score: float | None = Field(
        None, description="Mood score of the same-length period just before this one"
    )
    positive_share: float | None
    negative_share: float | None
    top_emotion: str | None

    sentiment_counts: dict[str, int]
    emotion_counts: dict[str, int]
    daily: list[DayMood]
    sessions: list[SessionMood]

    # Patterns (local time): when moods tend to be better or harder.
    weekdays: list[MoodBucket] = []
    times_of_day: list[MoodBucket] = []
    patterns: list[str] = Field(default_factory=list, description="Plain-English findings, strongest first")
