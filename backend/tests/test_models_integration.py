"""Integration tests with the REAL Hugging Face models (ONNX Runtime).

These prove the predictions come from the models, not hard-coded rules.
First run downloads ~250 MB; afterwards models load from the local cache.
Skip them with:  python -m pytest -m "not integration"
"""
import pytest

from app.core.config import get_settings
from app.services.mood.sentiment_service import SentimentService

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def service() -> SentimentService:
    svc = SentimentService()
    svc.load_models(get_settings())
    return svc


@pytest.mark.parametrize(
    "text, sentiment, emotion",
    [
        ("I finally got the job, I'm so happy!", "Positive", "Happy"),
        ("My dog passed away yesterday and I miss him so much.", "Negative", "Sad"),
        ("I'm furious, this is absolutely disgusting behaviour!", "Negative", "Angry"),
        ("This stupid app keeps crashing and I've tried everything.", "Negative", "Frustrated"),
        ("I don't understand what this error means at all.", "Negative", "Confused"),
        ("The meeting is scheduled for 3pm on Tuesday.", "Neutral", "Neutral"),
    ],
)
def test_real_models_detect_expected_mood(service, text, sentiment, emotion):
    result = service.analyze(text)
    assert result.sentiment == sentiment, result
    assert result.emotion == emotion, result


def test_probabilities_are_valid(service):
    result = service.analyze("Thanks so much for your help!")
    assert abs(sum(result.sentiment_scores.values()) - 1.0) < 0.01  # softmax sums to 1
    assert all(0.0 <= s <= 1.0 for s in result.emotion_scores.values())


def test_very_long_text_is_truncated_not_rejected(service):
    result = service.analyze("I am happy. " * 1000)  # far beyond 512 tokens
    assert result.sentiment in {"Positive", "Negative", "Neutral"}
