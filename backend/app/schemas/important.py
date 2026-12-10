"""Schemas for starred (important) messages."""
from datetime import datetime

from pydantic import BaseModel


class ImportantIn(BaseModel):
    important: bool


class ImportantOut(BaseModel):
    message_id: int
    important: bool


class ImportantItem(BaseModel):
    """One starred message on the Important page, with the chat it came from."""

    message_id: int
    session_id: str
    session_title: str
    role: str                    # "user" | "assistant"
    content: str
    created_at: datetime         # when the message was sent
    important_at: datetime       # when it was starred
    emotion: str | None = None   # the detected mood (user messages only)
