"""API tests for POST /api/analyze: success, validation and error handling."""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.mood.sentiment_service import SentimentService, get_sentiment_service


@pytest.fixture
def client(frustrated_service):
    # Swap the real (model-backed) service for the fake one for these tests.
    app.dependency_overrides[get_sentiment_service] = lambda: frustrated_service
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_analyze_returns_mood(client, frustrated_service):
    response = client.post("/api/analyze", json={"text": "  this keeps breaking  "})
    assert response.status_code == 200
    body = response.json()
    assert body["sentiment"] == "Negative"
    assert body["emotion"] == "Frustrated"
    assert set(body["emotion_scores"]) == {
        "Happy", "Sad", "Angry", "Frustrated", "Confused", "Neutral"
    }
    # Input is stripped before it reaches the models.
    assert frustrated_service._sentiment.calls == ["this keeps breaking"]


@pytest.mark.parametrize(
    "payload",
    [
        {},                       # missing field
        {"text": ""},             # empty
        {"text": "   \n\t "},     # whitespace only
        {"text": 123},            # wrong type
        {"text": "a" * 4001},     # too long (MAX_MESSAGE_LENGTH=4000)
    ],
)
def test_analyze_rejects_invalid_input(client, payload):
    assert client.post("/api/analyze", json=payload).status_code == 422


def test_analyze_returns_503_when_models_not_loaded():
    app.dependency_overrides[get_sentiment_service] = lambda: SentimentService()
    try:
        response = TestClient(app).post("/api/analyze", json={"text": "hello"})
        assert response.status_code == 503
        assert "not available" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()
