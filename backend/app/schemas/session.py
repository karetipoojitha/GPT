"""Schemas for chat sessions and stored messages."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.chat import clean_message


def clean_title(value: str) -> str:
    value = " ".join(value.split())
    if not value:
        raise ValueError("Title must not be empty")
    return value


class SessionCreate(BaseModel):
    title: str | None = Field(default=None, max_length=200)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str | None) -> str | None:
        return clean_title(value) if value is not None else None


class SessionUpdate(BaseModel):
    title: str = Field(..., max_length=200)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        return clean_title(value)


class SessionOut(BaseModel):
    # from_attributes: build this schema directly from an ORM object.
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int = 0


class SourceOut(BaseModel):
    """A link read for a message (its text isn't sent to the browser)."""

    url: str
    kind: str                 # "web" | "youtube" | "pdf" | "text"
    title: str | None = None
    ok: bool = False          # some content could be read
    truncated: bool = False   # only the first part was read
    note: str | None = None   # a problem or caveat, in plain words
    source: str = "link"      # "link" or "file" (for a file, url is its name)


MAX_FILE_TEXT = 200_000


class FileOut(BaseModel):
    """What was read from an attached file (POST /api/files/read)."""

    name: str
    kind: str                 # "pdf" | "docx" | "text" | "csv" | "file" (unsupported)
    title: str | None = None
    text: str = ""
    truncated: bool = False
    note: str | None = None
    ok: bool = False

    @classmethod
    def from_content(cls, content) -> "FileOut":
        return cls(name=content.url, kind=content.kind, title=content.title, text=content.text,
                   truncated=content.truncated, note=content.note, ok=content.ok)


class FileIn(BaseModel):
    """A file read by /api/files/read, sent back with the message it belongs to."""

    name: str = Field(..., min_length=1, max_length=255)
    kind: str = Field(..., max_length=16)
    title: str | None = Field(default=None, max_length=500)
    text: str = Field(default="", max_length=MAX_FILE_TEXT)
    truncated: bool = False
    note: str | None = Field(default=None, max_length=1000)

    def to_content(self):
        from app.services.readers.link_reader import LinkContent

        return LinkContent(url=self.name, kind=self.kind, title=self.title, text=self.text,
                           truncated=self.truncated, note=self.note, source="file")


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: str
    content: str
    created_at: datetime
    # Mood: set on user messages
    sentiment: str | None = None
    sentiment_confidence: float | None = None
    emotion: str | None = None
    emotion_confidence: float | None = None
    sentiment_scores: dict[str, float] | None = None
    emotion_scores: dict[str, float] | None = None
    top_raw_emotions: list[dict] | None = None  # strongest GoEmotions labels
    # LLM metrics: set on assistant messages
    latency_ms: int | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    model: str | None = None
    rating: int | None = None  # the user's 👍 (1) / 👎 (-1), Phase 7
    support_type: str | None = None  # "check_in" | "crisis" (mood check-ins & support)
    important: bool = False  # starred by the user (⭐ Important page)
    # Links read for this user message; built from the stored `context`.
    sources: list[SourceOut] | None = Field(default=None, validation_alias="context")


class SessionDetail(SessionOut):
    messages: list[MessageOut]


class SendMessageRequest(BaseModel):
    message: str = Field(..., examples=["Can you help me plan my week?"])
    files: list[FileIn] = Field(default_factory=list, max_length=2)   # attached files, already read

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        return clean_message(value)


class RedoRequest(BaseModel):
    """Redo the latest exchange: no message = regenerate the reply, a message = edit and resend."""

    message: str | None = Field(default=None, examples=["Can you help me plan my month?"])

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str | None) -> str | None:
        return clean_message(value) if value is not None else None


class SendMessageResponse(BaseModel):
    session: SessionOut
    user_message: MessageOut
    assistant_message: MessageOut
