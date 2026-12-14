"""Regenerate a reply / edit and resend the latest message (streamed)."""
import httpx
import openai
import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_db, get_llm_service
from app.core.config import Settings
from app.main import app
from app.models.chat import Message
from app.models.monitoring import Evaluation, Feedback, LLMCall
from app.services.chat.llm_service import LLMService
from app.services.mood.sentiment_service import get_sentiment_service
from tests.fakes import StreamingChatModel
from tests.test_streaming import parse_sse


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


def send(client, session_id, message):
    events = parse_sse(client.post(f"/api/sessions/{session_id}/messages/stream", json={"message": message}).text)
    return events[-1][1]   # the `done` data


def redo(client, session_id, reply_id, message=None):
    body = {"message": message} if message is not None else None
    return client.post(f"/api/sessions/{session_id}/messages/{reply_id}/redo/stream", json=body)


@pytest.fixture
def chat(client):
    """A chat with two exchanges; returns (session id, last done data)."""
    session_id = client.post("/api/sessions").json()["id"]
    send(client, session_id, "first question")
    return session_id, send(client, session_id, "second question")


def contents(db_session):
    return [(m.role, m.content) for m in db_session.query(Message).order_by(Message.id)]


def test_regenerate_replaces_only_the_latest_reply(client, chat, db_session, model):
    session_id, last = chat
    model.pieces = ["A ", "fresh ", "answer."]
    response = redo(client, session_id, last["assistant_message"]["id"])

    events = parse_sse(response.text)
    assert [name for name, _ in events] == ["mood", "token", "token", "token", "done"]
    done = events[-1][1]
    assert done["user_message"]["content"] == "second question"   # same question
    assert done["assistant_message"]["content"] == "A fresh answer."
    assert done["session"]["message_count"] == 4

    assert contents(db_session) == [
        ("user", "first question"), ("assistant", "Here is a streamed answer."),
        ("user", "second question"), ("assistant", "A fresh answer."),
    ]
    # The model saw only the first exchange as memory, not the reply being replaced.
    sent = [m.content for m in model.received[-1]]
    assert sent[-1] == "second question"
    assert sent.count("Here is a streamed answer.") == 1


def test_edit_and_resend_replaces_the_message_and_reply(client, chat, db_session):
    session_id, last = chat
    response = redo(client, session_id, last["assistant_message"]["id"], "  second question, fixed  ")
    assert parse_sse(response.text)[-1][1]["user_message"]["content"] == "second question, fixed"
    assert [c for _, c in contents(db_session)][2:] == ["second question, fixed", "Here is a streamed answer."]


def test_old_reply_rows_go_but_its_call_log_stays(client, chat, db_session):
    session_id, last = chat
    old_id = last["assistant_message"]["id"]
    client.put(f"/api/messages/{old_id}/feedback", json={"rating": -1})
    redo(client, session_id, old_id)

    assert db_session.get(Message, old_id) is None
    assert db_session.query(Feedback).filter_by(message_id=old_id).count() == 0
    assert db_session.query(Evaluation).filter_by(message_id=old_id).count() == 0
    calls = db_session.query(LLMCall).order_by(LLMCall.id).all()
    assert len(calls) == 3                       # every call used tokens, so all are logged
    assert calls[1].message_id is None           # the replaced reply's call, unlinked
    assert calls[2].message_id is not None


def test_only_the_latest_reply_can_be_redone(client, db_session):
    session_id = client.post("/api/sessions").json()["id"]
    first = send(client, session_id, "first question")
    send(client, session_id, "second question")

    for reply_id in [first["assistant_message"]["id"], first["user_message"]["id"], 999]:
        response = redo(client, session_id, reply_id)
        assert response.status_code == 409, reply_id
        assert "latest reply" in response.json()["detail"]
    assert len(contents(db_session)) == 4


def test_redo_in_unknown_chat_is_404(client):
    assert redo(client, "nope", 1).status_code == 404


def test_edit_validation(client, chat):
    session_id, last = chat
    assert redo(client, session_id, last["assistant_message"]["id"], "   ").status_code == 422


def test_failed_redo_keeps_the_old_exchange(client, chat, db_session, model):
    session_id, last = chat
    before = contents(db_session)
    model.fail_after = 1
    model.error = openai.APITimeoutError(request=httpx.Request("POST", "https://example.test"))

    events = parse_sse(redo(client, session_id, last["assistant_message"]["id"], "changed").text)
    assert events[-1][0] == "error"
    assert contents(db_session) == before


def test_editing_the_first_message_renames_the_chat(client, db_session):
    session_id = client.post("/api/sessions").json()["id"]
    done = send(client, session_id, "helo wrld")
    redone = parse_sse(redo(client, session_id, done["assistant_message"]["id"], "hello world").text)[-1][1]
    assert redone["session"]["title"] == "hello world"


def test_a_title_the_user_chose_is_kept(client):
    session_id = client.post("/api/sessions").json()["id"]
    done = send(client, session_id, "helo wrld")
    client.patch(f"/api/sessions/{session_id}", json={"title": "My own title"})
    redone = parse_sse(redo(client, session_id, done["assistant_message"]["id"], "hello world").text)[-1][1]
    assert redone["session"]["title"] == "My own title"
