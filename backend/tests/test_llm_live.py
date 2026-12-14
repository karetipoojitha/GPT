"""Live test against the LLM configured in backend/.env (Azure or GitHub Models).

Skipped automatically until the selected provider has real credentials.
Run only this:  python -m pytest -m live_llm
"""
import pytest

from app.core.config import get_settings
from app.services.chat.llm_service import LLMService
from app.services.mood.sentiment_service import MoodAnalysis

settings = get_settings()

pytestmark = [
    pytest.mark.live_llm,
    pytest.mark.skipif(
        not settings.llm_configured,
        reason=f"LLM provider '{settings.llm_provider}' not configured in .env",
    ),
]


def test_real_llm_reply():
    mood = MoodAnalysis(
        sentiment="Negative", sentiment_confidence=0.9, sentiment_scores={},
        emotion="Confused", emotion_confidence=0.9, emotion_scores={},
    )
    reply = LLMService(settings).generate_reply("What does HTTP 404 mean? Answer in one sentence.", mood)
    assert reply.content.strip()
    assert reply.latency_ms > 0
