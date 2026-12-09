"""Request/response schemas for the analysis endpoint.

Pydantic validates incoming JSON before the route runs; invalid input gets an
automatic 422 response describing what was wrong.
"""
from pydantic import BaseModel, Field, field_validator

from app.core.config import get_settings


class AnalyzeRequest(BaseModel):
    text: str = Field(..., description="The message to analyse", examples=["I love this!"])

    @field_validator("text")
    @classmethod
    def validate_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Text must not be empty")
        max_len = get_settings().max_message_length
        if len(value) > max_len:
            raise ValueError(f"Text must be at most {max_len} characters")
        return value


class EmotionScore(BaseModel):
    label: str
    score: float


class AnalyzeResponse(BaseModel):
    sentiment: str = Field(..., examples=["Positive"])
    sentiment_confidence: float
    sentiment_scores: dict[str, float]
    emotion: str = Field(..., examples=["Happy"])
    emotion_confidence: float
    emotion_scores: dict[str, float]
    top_raw_emotions: list[EmotionScore]
