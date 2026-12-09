from pydantic import BaseModel


class TranscriptOut(BaseModel):
    text: str
    language: str | None = None
    duration: float | None = None   # seconds of audio
