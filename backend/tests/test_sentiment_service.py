"""Unit tests for the sentiment service's business logic (fake models)."""
import pytest

from app.core.exceptions import ModelNotReadyError
from app.services.mood.sentiment_service import (
    EMOTION_GROUPS,
    MOOD_EMOTIONS,
    SentimentService,
    group_emotions,
)

# The 28 labels the GoEmotions model outputs.
GOEMOTIONS_LABELS = {
    "admiration", "amusement", "anger", "annoyance", "approval", "caring", "confusion",
    "curiosity", "desire", "disappointment", "disapproval", "disgust", "embarrassment",
    "excitement", "fear", "gratitude", "grief", "joy", "love", "nervousness", "optimism",
    "pride", "realization", "relief", "remorse", "sadness", "surprise", "neutral",
}


def test_every_goemotions_label_is_mapped():
    assert set(EMOTION_GROUPS) == GOEMOTIONS_LABELS
    assert set(EMOTION_GROUPS.values()) == set(MOOD_EMOTIONS)


def test_group_emotions_takes_max_per_group():
    grouped = group_emotions({"joy": 0.6, "excitement": 0.8, "sadness": 0.1})
    assert grouped["Happy"] == 0.8      # max(joy, excitement), not the sum
    assert grouped["Sad"] == 0.1
    assert grouped["Angry"] == 0.0      # groups with no scores default to 0
    assert set(grouped) == set(MOOD_EMOTIONS)


def test_analyze_combines_both_models(frustrated_service):
    result = frustrated_service.analyze("this keeps breaking")
    assert result.sentiment == "Negative"
    assert result.sentiment_confidence == 0.9
    assert result.emotion == "Frustrated"
    assert result.emotion_confidence == 0.7
    assert result.top_raw_emotions[0] == {"label": "annoyance", "score": 0.7}
    assert len(result.top_raw_emotions) == 3


def test_analyze_before_models_loaded_raises():
    with pytest.raises(ModelNotReadyError):
        SentimentService().analyze("hello")
