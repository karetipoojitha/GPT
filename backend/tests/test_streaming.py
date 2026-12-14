"""Streaming replies: the LLM service's stream_reply and the SSE endpoint."""
import json

import httpx
import openai
import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_db, get_llm_service
from app.core.config import Settings
from app.core.exceptions import LLMServiceError
from app.main import app
from app.models.chat import Message
from app.models.monitoring import LLMCall
from app.services.chat.llm_service import LLMService
from app.services.mood.sentiment_service import MoodAnalysis, get_sentiment_service
from tests.fakes import RecordingChatModel, StreamingChatModel


def make_mood() -> MoodAnalysis:
    return MoodAnalysis(
        sentiment="Negative", sentiment_confidence=0.8, sentiment_scores={},
        emotion="Frustrated", emotion_confidence=0.9, emotion_scores={},
    )


def run_stream(generator):
    """Collect a generator's yielded pieces and its return value."""
    pieces = []
    while True:
        try:
            pieces.append(next(generator))
        except StopIteration as stop:
            return pieces, stop.value


# ---------- LLM service ----------
def test_stream_reply_yields_pieces_and_returns_the_full_reply():
    service = LLMService(Settings(), chat_model=StreamingChatModel())
    pieces, reply = run_stream(service.stream_reply("help", make_mood()))

    assert pieces == ["Here ", "is ", "a ", "streamed ", "answer."]   # the empty usage chunk is skipped
    assert reply.content == "Here is a streamed answer."
    assert (reply.prompt_tokens, reply.completion_tokens, reply.total_tokens) == (100, 5, 105)
    assert reply.model == "fake-stream" and reply.finish_reason == "stop"
    assert reply.latency_ms >= 0


def test_models_without_streaming_still_work_as_one_piece():
    # LangChain falls back to a normal call when a model can't stream.
    service = LLMService(Settings(), chat_model=RecordingChatModel(received=[], reply="All at once."))
    pieces, reply = run_stream(service.stream_reply("help", make_mood()))
    assert pieces == ["All at once."]
    assert reply.content == "All at once." and reply.total_tokens == 150


def test_stream_errors_become_safe_messages():
    request = httpx.Request("POST", "https://example.test")
    error = openai.RateLimitError("secret details", response=httpx.Response(429, request=request), body=None)
    service = LLMService(Settings(), chat_model=StreamingChatModel(fail_after=2, error=error))
    with pytest.raises(LLMServiceError) as info:
        run_stream(service.stream_reply("help", make_mood()))
    assert info.value.status_code == 429
    assert "secret" not in info.value.user_message


def test_real_clients_ask_for_token_usage_when_streaming():
    settings = Settings(
        llm_provider="openai_compatible",
        openai_compatible_api_key="test-key",
        openai_compatible_base_url="https://api.example.test/v1",
    )
    assert LLMService(settings).chat_model.stream_usage is True


# ---------- API (Server-Sent Events) ----------
@pytest.fixture
def model():
    return StreamingChatModel(received=[])


@pytest.fixture
def client(db_session, frustrated_service, model):
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_sentiment_service] = lambda: frustrated_service
    app.dependency_overrides[get_llm_service] = lambda: LLMService(Settings(), chat_model=model)
    yield TestClient(app)
    app.dependency_overrides.clear()


def parse_sse(text: str) -> list[tuple[str, dict]]:
    """Split an SSE body into (event, data) pairs."""
    events = []
    for block in text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((fields["event"], json.loads(fields["data"])))
    return events


def stream(client, session_id, message="My build keeps failing"):
    return client.post(f"/api/sessions/{session_id}/messages/stream", json={"message": message})


def new_session(client):
    return client.post("/api/sessions").json()["id"]


def test_stream_sends_mood_then_tokens_then_done(client, db_session):
    session_id = new_session(client)
    response = stream(client, session_id)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(response.text)
    names = [name for name, _ in events]
    assert names == ["mood"] + ["token"] * 5 + ["done"]

    assert events[0][1]["emotion"] == "Frustrated"
    assert "".join(data["text"] for name, data in events if name == "token") == "Here is a streamed answer."

    done = events[-1][1]
    assert done["assistant_message"]["content"] == "Here is a streamed answer."
    assert done["assistant_message"]["total_tokens"] == 105
    assert done["user_message"]["emotion"] == "Frustrated"
    assert done["session"]["message_count"] == 2
    assert done["session"]["title"] == "My build keeps failing"

    # Saved exactly as the normal endpoint saves it, and logged for monitoring.
    assert db_session.query(Message).count() == 2
    call = db_session.query(LLMCall).one()
    assert call.status == "ok" and call.finish_reason == "stop" and call.message_id is not None


def test_stream_uses_saved_history_as_memory(client, model):
    session_id = new_session(client)
    stream(client, session_id, "first question")
    stream(client, session_id, "second question")
    contents = [m.content for m in model.received[1]]
    assert "first question" in contents and "Here is a streamed answer." in contents


def test_unknown_chat_is_a_normal_404(client):
    response = stream(client, "nope")
    assert response.status_code == 404
    assert response.json()["detail"] == "Chat session not found."


def test_invalid_message_is_a_normal_422(client):
    assert stream(client, new_session(client), "   ").status_code == 422


def test_failure_mid_stream_sends_error_event_and_saves_nothing(client, db_session, model):
    request = httpx.Request("POST", "https://example.test")
    model.fail_after = 2
    model.error = openai.APITimeoutError(request=request)

    response = stream(client, new_session(client))
    assert response.status_code == 200   # already sent before the failure
    events = parse_sse(response.text)
    assert [name for name, _ in events] == ["mood", "token", "token", "error"]
    assert events[-1][1] == {"detail": "The AI service took too long to respond. Please try again.", "status": 504}

    assert db_session.query(Message).count() == 0     # a retry is safe
    call = db_session.query(LLMCall).one()             # but the failure is on the monitoring page
    assert call.status == "error" and call.error_type == "APITimeoutError"


def test_stream_needs_login(client):
    from app.api.dependencies import get_current_user

    session_id = new_session(client)
    app.dependency_overrides.pop(get_current_user)
    assert stream(client, session_id).status_code == 401
