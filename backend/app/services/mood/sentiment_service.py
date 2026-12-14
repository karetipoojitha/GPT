"""Sentiment & emotion analysis service.

Combines two pretrained Hugging Face models:
  1. Sentiment model -> Positive / Negative / Neutral
  2. GoEmotions model -> 28 fine-grained emotions, grouped into MoodGPT's
     emotions: Happy, Sad, Angry, Frustrated, Confused, Neutral

All scores come from the models. The grouping below only decides which
MoodGPT emotion each GoEmotions label counts toward.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from typing import Protocol

from app.core.exceptions import ModelNotReadyError

logger = logging.getLogger(__name__)


class TextClassifier(Protocol):
    """Anything with predict(text) -> {label: probability}. Lets tests use fakes."""

    def predict(self, text: str) -> dict[str, float]: ...


# GoEmotions label -> MoodGPT emotion. Edit here to change the grouping.
EMOTION_GROUPS: dict[str, str] = {
    # Happy: positive emotions
    "joy": "Happy", "amusement": "Happy", "excitement": "Happy", "gratitude": "Happy",
    "love": "Happy", "optimism": "Happy", "admiration": "Happy", "approval": "Happy",
    "caring": "Happy", "pride": "Happy", "relief": "Happy",
    # Sad: low-energy distress
    "sadness": "Sad", "grief": "Sad", "disappointment": "Sad", "remorse": "Sad",
    "embarrassment": "Sad", "fear": "Sad", "nervousness": "Sad",
    # Angry: high-intensity hostility
    "anger": "Angry", "disgust": "Angry",
    # Frustrated: irritation, things not working
    "annoyance": "Frustrated", "disapproval": "Frustrated",
    # Confused: not understanding
    "confusion": "Confused",
    # Neutral: no strong emotion, or informational states
    "neutral": "Neutral", "curiosity": "Neutral", "realization": "Neutral",
    "surprise": "Neutral", "desire": "Neutral",
}

MOOD_EMOTIONS = ["Happy", "Sad", "Angry", "Frustrated", "Confused", "Neutral"]
SENTIMENT_LABELS = {"positive": "Positive", "negative": "Negative", "neutral": "Neutral"}


@dataclass
class MoodAnalysis:
    sentiment: str                       # Positive | Negative | Neutral
    sentiment_confidence: float          # 0..1
    sentiment_scores: dict[str, float]   # all three sentiment probabilities
    emotion: str                         # one of MOOD_EMOTIONS
    emotion_confidence: float            # 0..1
    emotion_scores: dict[str, float]     # score per MoodGPT emotion
    top_raw_emotions: list[dict] = field(default_factory=list)  # top GoEmotions labels


def group_emotions(raw: dict[str, float]) -> dict[str, float]:
    """Collapse 28 GoEmotions scores into MoodGPT's 6 emotions.

    GoEmotions is multi-label (sigmoid), so scores don't sum to 1. Summing a
    group could exceed 1, so each group takes its strongest member (max).
    """
    grouped = {emotion: 0.0 for emotion in MOOD_EMOTIONS}
    for label, score in raw.items():
        group = EMOTION_GROUPS.get(label)
        if group is None:
            logger.warning("Unmapped emotion label from model: %s", label)
            continue
        grouped[group] = max(grouped[group], score)
    return grouped


class SentimentService:
    """Holds the two classifiers and turns their output into a MoodAnalysis."""

    def __init__(self) -> None:
        self._sentiment: TextClassifier | None = None
        self._emotion: TextClassifier | None = None
        self._lock = threading.Lock()

    @property
    def is_ready(self) -> bool:
        return self._sentiment is not None and self._emotion is not None

    def set_classifiers(self, sentiment: TextClassifier, emotion: TextClassifier) -> None:
        self._sentiment, self._emotion = sentiment, emotion

    def load_models(self, settings) -> None:
        """Download (first run) and load both ONNX models. Thread-safe, runs once."""
        with self._lock:
            if self.is_ready:
                return
            # Imported here so tests that use fake classifiers never load ONNX.
            from app.ml.onnx_classifier import OnnxTextClassifier

            sentiment = OnnxTextClassifier(
                settings.sentiment_model, settings.sentiment_onnx_file, "softmax"
            )
            emotion = OnnxTextClassifier(
                settings.emotion_model, settings.emotion_onnx_file, "sigmoid"
            )
            self.set_classifiers(sentiment, emotion)

    def analyze(self, text: str) -> MoodAnalysis:
        if not self.is_ready:
            raise ModelNotReadyError("Sentiment models are not loaded")

        sentiment_raw = self._sentiment.predict(text)
        sentiment_scores = {
            SENTIMENT_LABELS.get(k.lower(), k.title()): round(v, 4)
            for k, v in sentiment_raw.items()
        }
        sentiment = max(sentiment_scores, key=sentiment_scores.get)

        emotion_raw = self._emotion.predict(text)
        emotion_scores = {k: round(v, 4) for k, v in group_emotions(emotion_raw).items()}
        emotion = max(emotion_scores, key=emotion_scores.get)

        top_raw = sorted(emotion_raw.items(), key=lambda kv: kv[1], reverse=True)[:3]

        return MoodAnalysis(
            sentiment=sentiment,
            sentiment_confidence=sentiment_scores[sentiment],
            sentiment_scores=sentiment_scores,
            emotion=emotion,
            emotion_confidence=emotion_scores[emotion],
            emotion_scores=emotion_scores,
            top_raw_emotions=[{"label": k, "score": round(v, 4)} for k, v in top_raw],
        )


# One shared instance for the whole app (models are large: load them once).
sentiment_service = SentimentService()


def get_sentiment_service() -> SentimentService:
    """FastAPI dependency. Tests override this to inject a fake service."""
    return sentiment_service
