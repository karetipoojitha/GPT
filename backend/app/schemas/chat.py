"""Schemas for the mood-aware reply endpoint."""
from typing import Literal

from pydantic import BaseModel, Field, ValidationInfo, field_validator

from app.core.config import get_settings
from app.schemas.analysis import AnalyzeResponse


# Replies can be far longer than user messages (LLM_MAX_TOKENS up to 16,000 tokens).
MAX_ASSISTANT_LENGTH = 100_000


def clean_message(value: str) -> str:
    """Shared rule for any chat text: trimmed, not empty, not too long."""
    value = value.strip()
    if not value:
        raise ValueError("Message must not be empty")
    max_len = get_settings().max_message_length
    if len(value) > max_len:
        raise ValueError(f"Message must be at most {max_len} characters")
    return value


class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]   # anything else is rejected with 422
    content: str

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str, info: ValidationInfo) -> str:
        # User turns follow the normal message rules. Earlier replies are sent back as
        # they were, so they only get a generous size limit.
        if info.data.get("role") == "assistant":
            if len(value) > MAX_ASSISTANT_LENGTH:
                raise ValueError(f"Assistant messages must be at most {MAX_ASSISTANT_LENGTH} characters")
            return value
        return clean_message(value)


class ReplyRequest(BaseModel):
    message: str = Field(..., examples=["I don't understand why my code keeps failing"])
    # Phase 3: the client sends earlier turns. Phase 4 loads them from SQLite.
    history: list[HistoryMessage] = Field(default_factory=list, max_length=100)

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        return clean_message(value)


class ReplyMetrics(BaseModel):
    latency_ms: int
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    model: str | None


class ReplyResponse(BaseModel):
    reply: str
    mood: AnalyzeResponse
    metrics: ReplyMetrics
    support_type: str | None = None   # "crisis": show helpline numbers with this reply
