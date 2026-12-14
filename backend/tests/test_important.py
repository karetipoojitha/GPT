"""Important messages: star / unstar any message and list them all in one place."""
import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_llm_service, get_sentiment_service
from app.core.config import Settings
from app.db.database import get_db
from app.main import app
from app.models.chat import ChatSession, Message
from app.models.user import User
from app.services.chat.llm_service import LLMService
from tests.fakes import RecordingChatModel


@pytest.fixture
def client(db_session, frustrated_service):
    model = RecordingChatModel(received=[], reply="Here is a calm, helpful answer for you.")
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_sentiment_service] = lambda: frustrated_service
    app.dependency_overrides[get_llm_service] = lambda: LLMService(Settings(), chat_model=model)
    yield TestClient(app)
    app.dependency_overrides.clear()


def send(client, text="It keeps crashing!", title=None):
    session = client.post("/api/sessions", json={"title": title} if title else {}).json()
    response = client.post(f"/api/sessions/{session['id']}/messages", json={"message": text})
    assert response.status_code == 200
    return response.json()


def star(client, message_id, important=True):
    return client.put(f"/api/messages/{message_id}/important", json={"important": important})


def test_messages_start_unstarred(client):
    data = send(client)
    assert data["user_message"]["important"] is False
    assert data["assistant_message"]["important"] is False
    assert client.get("/api/important").json() == []


def test_star_a_reply_and_a_question(client):
    data = send(client, "Remember: exam on Friday", title="Exams")
    question, reply = data["user_message"], data["assistant_message"]

    assert star(client, reply["id"]).json() == {"message_id": reply["id"], "important": True}
    assert star(client, question["id"]).status_code == 200

    items = client.get("/api/important").json()
    # Most recently starred first.
    assert [i["message_id"] for i in items] == [question["id"], reply["id"]]
    assert items[0]["role"] == "user"
    assert items[0]["content"] == "Remember: exam on Friday"
    assert items[0]["session_title"] == "Exams"
    assert items[0]["session_id"] == data["session"]["id"]
    assert items[0]["emotion"] == "Frustrated"
    assert items[1]["role"] == "assistant" and items[1]["emotion"] is None

    # The chat itself shows the stars too, so the buttons are filled in after a reload.
    detail = client.get(f"/api/sessions/{data['session']['id']}").json()
    assert [m["important"] for m in detail["messages"]] == [True, True]


def test_unstar_removes_it_from_the_list(client):
    reply = send(client)["assistant_message"]
    star(client, reply["id"])
    assert star(client, reply["id"], False).json()["important"] is False
    assert client.get("/api/important").json() == []


def test_starring_twice_keeps_the_first_time(client):
    reply = send(client)["assistant_message"]
    star(client, reply["id"])
    first = client.get("/api/important").json()[0]["important_at"]
    star(client, reply["id"])
    assert client.get("/api/important").json()[0]["important_at"] == first


def test_unknown_message_is_404(client):
    assert star(client, 999_999).status_code == 404


def test_someone_elses_message_is_404_and_never_listed(client, db_session):
    other = User(username="someone", password_hash="x")
    db_session.add(other)
    db_session.commit()
    chat = ChatSession(title="Private", user_id=other.id)
    chat.messages.append(Message(role="user", content="my secret"))
    db_session.add(chat)
    db_session.commit()
    secret = chat.messages[0]

    assert star(client, secret.id).status_code == 404
    db_session.refresh(secret)
    assert secret.important_at is None

    # Even if it were starred by its owner, it never shows up for this user.
    secret.important_at = secret.created_at
    db_session.commit()
    assert client.get("/api/important").json() == []


def test_deleting_the_chat_removes_its_starred_messages(client):
    data = send(client)
    star(client, data["assistant_message"]["id"])
    client.delete(f"/api/sessions/{data['session']['id']}")
    assert client.get("/api/important").json() == []


def test_bad_body_is_422(client):
    reply = send(client)["assistant_message"]
    assert client.put(f"/api/messages/{reply['id']}/important", json={}).status_code == 422
