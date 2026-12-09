"""Schemas for the weekly mood reflection (/api/insights/week)."""
from datetime import date, datetime

from pydantic import BaseModel


class ReflectionOut(BaseModel):
    period_start: date
    period_end: date
    created_at: datetime
    message_count: int
    summary: str
    themes: list[str]
    lifts: list[str]
    suggestion: str

    model_config = {"from_attributes": True}


class WeekOut(BaseModel):
    reflection: ReflectionOut | None   # the latest one (may be from an earlier day)
    is_today: bool                     # written today?
    messages: int                      # messages in the last 7 days
    new_messages: int                  # ...not yet in today's reflection
    can_write: bool                    # enough messages, and something new to reflect on
    min_messages: int
