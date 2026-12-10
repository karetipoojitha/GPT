"""Schemas for the daily mood check-in."""
import re

from pydantic import BaseModel, Field, field_validator

from app.schemas.session import SessionOut

TIME_RULE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class CheckinSettings(BaseModel):
    """The user's daily check-in time in their local time ("21:00"), or null for off,
    and whether MoodGPT follows up after a hard day (left out of a PUT = unchanged)."""

    time: str | None = Field(default=None, examples=["21:00"])
    follow_ups: bool | None = None

    @field_validator("time")
    @classmethod
    def validate_time(cls, value: str | None) -> str | None:
        if value is not None and not TIME_RULE.match(value):
            raise ValueError("Time must look like 21:00 (24-hour clock)")
        return value


class CheckinToday(BaseModel):
    """The check-in chat if one was just created, otherwise null."""

    session: SessionOut | None = None
