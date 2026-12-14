"""API tests for chat sessions: CRUD, sending messages, memory from SQLite."""
import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_db, get_llm_service
from app.core.config import Settings
from app.main import app
from app.models.chat import Message
from app.services.chat.llm_service import LLMService
from app.services.mood.sentiment_service import get_sentiment_service
from tests.fakes import FailingChatModel, RecordingChatModel


@pytest.fixture
def fake_model():
    return RecordingChatModel(received=[], reply="Here's how to fix it.")


@pytest.fixture
def client(db_session, frustrated_service, fake_model):
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_sentiment_service] = lambda: frustrated_service
    app.dependency_overrides[get_llm_service] = lambda: LLMService(Settings(), chat_model=fake_model)
    yield TestClient(app)
    app.dependency_overrides.clear()


def new_session(client, **body):
    response = client.post("/api/sessions", json=body or None)
    assert response.status_code == 201
    return response.json()


# ---------- CRUD ----------
def test_create_list_rename_delete(client):
    created = new_session(client)
    assert created["title"] == "New chat" and created["message_count"] == 0

    assert [s["id"] for s in client.get("/api/sessions").json()] == [created["id"]]

    renamed = client.patch(f"/api/sessions/{created['id']}", json={"title": "  My   plans "})
    assert renamed.json()["title"] == "My plans"

    assert client.delete(f"/api/sessions/{created['id']}").status_code == 204
    assert client.get("/api/sessions").json() == []


def test_unknown_session_returns_404(client):
    for method, url, body in [
        ("get", "/api/sessions/nope", None),
        ("patch", "/api/sessions/nope", {"title": "x"}),
        ("delete", "/api/sessions/nope", None),
        ("post", "/api/sessions/nope/messages", {"message": "hi"}),
    ]:
        response = client.request(method.upper(), url, json=body)
        assert response.status_code == 404, url
        assert response.json()["detail"] == "Chat session not found."


@pytest.mark.parametrize("body", [{"title": ""}, {"title": "   "}, {"title": "x" * 201}])
def test_rename_validation(client, body):
    session = new_session(client)
    assert client.patch(f"/api/sessions/{session['id']}", json=body).status_code == 422


# ---------- messages ----------
def test_send_message_saves_exchange_with_mood_and_metrics(client):
    session = new_session(client)
    response = client.post(f"/api/sessions/{session['id']}/messages", json={"message": "My build keeps failing"})
    assert response.status_code == 200
    body = response.json()
    assert body["user_message"]["emotion"] == "Frustrated"
    assert body["assistant_message"]["content"] == "Here's how to fix it."
    assert body["assistant_message"]["total_tokens"] == 150
    # Full analysis is returned so the UI can show the score bars.
    assert set(body["user_message"]["sentiment_scores"]) == {"Positive", "Negative", "Neutral"}
    assert body["user_message"]["top_raw_emotions"]
    assert body["assistant_message"]["prompt_tokens"] is not None
    assert body["assistant_message"]["completion_tokens"] is not None
    assert body["session"]["message_count"] == 2
    assert body["session"]["title"] == "My build keeps failing"      # auto-title

    detail = client.get(f"/api/sessions/{session['id']}").json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]


def test_memory_comes_from_the_database(client, fake_model):
    session = new_session(client)
    url = f"/api/sessions/{session['id']}/messages"
    client.post(url, json={"message": "What is an API?"})
    client.post(url, json={"message": "Explain that more simply"})

    second_call = fake_model.received[1]
    contents = [m.content for m in second_call[1:]]        # skip the system prompt
    assert contents == ["What is an API?", "Here's how to fix it.", "Explain that more simply"]


def test_title_not_overwritten_after_first_message(client):
    session = new_session(client, title="Custom")
    client.post(f"/api/sessions/{session['id']}/messages", json={"message": "hello"})
    assert client.get(f"/api/sessions/{session['id']}").json()["title"] == "Custom"


def test_long_first_message_gives_short_title(client):
    session = new_session(client)
    body = client.post(
        f"/api/sessions/{session['id']}/messages", json={"message": "word " * 50}
    ).json()
    assert len(body["session"]["title"]) <= 60 and body["session"]["title"].endswith("…")


def test_failed_llm_call_saves_nothing(client, db_session):
    session = new_session(client)
    app.dependency_overrides[get_llm_service] = lambda: LLMService(
        Settings(), chat_model=FailingChatModel(error=RuntimeError("down"))
    )
    response = client.post(f"/api/sessions/{session['id']}/messages", json={"message": "hi"})
    assert response.status_code == 502
    assert db_session.query(Message).count() == 0


@pytest.mark.parametrize("body", [{"message": ""}, {"message": "  "}, {}, {"message": "a" * 4001}])
def test_send_message_validation(client, body):
    session = new_session(client)
    assert client.post(f"/api/sessions/{session['id']}/messages", json=body).status_code == 422
