"""Phase 8: edge cases found while hardening the app."""
import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api.dependencies import get_chat_service, get_llm_service, get_sentiment_service
from app.core.config import Settings
from app.core.exceptions import SessionNotFoundError
from app.core.logging_config import RedactSecretsFilter
from app.db.database import get_db, utcnow
from app.db.monitoring import MonitoringRepository
from app.db.chats import ChatRepository
from app.main import app
from app.models.chat import Message
from app.models.monitoring import Evaluation, Feedback, LLMCall
from app.services.chat.chat_service import ChatService, make_title
from app.services.monitoring.evaluation_service import EvaluationService
from app.services.chat.llm_service import LLMService
from app.services.chat.memory_service import MemoryService
from tests.fakes import RecordingChatModel


@pytest.fixture
def client(db_session, frustrated_service):
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_sentiment_service] = lambda: frustrated_service
    app.dependency_overrides[get_llm_service] = lambda: LLMService(
        Settings(), chat_model=RecordingChatModel(received=[], reply="A plain answer in words, long enough.")
    )
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_timestamps_always_increase():
    """Windows' clock ticks every ~16 ms; utcnow() must still never repeat."""
    stamps = [utcnow() for _ in range(1000)]
    assert all(a < b for a, b in zip(stamps, stamps[1:]))


def test_two_first_ratings_at_once_do_not_crash(client, db_session):
    session = client.post("/api/sessions").json()
    reply_id = client.post(f"/api/sessions/{session['id']}/messages", json={"message": "hi"}).json()[
        "assistant_message"]["id"]
    repo = MonitoringRepository(db_session)
    message = repo.get_message(reply_id)
    assert message.feedback is None
    # Another request saves the first rating after we loaded the message...
    db_session.execute(text(f"INSERT INTO feedback (message_id, rating, created_at, updated_at) "
                            f"VALUES ({reply_id}, 1, '2026-01-01', '2026-01-01')"))
    db_session.commit()                                  # (the other request has finished)
    # ...so our insert hits the UNIQUE rule: it must become an update, not a 500.
    feedback = repo.set_feedback(message, -1, None)
    assert feedback.rating == -1
    assert db_session.query(Feedback).count() == 1


def test_chat_deleted_while_reply_is_generated(db_session, frustrated_service):
    repo = ChatRepository(db_session)
    session = repo.create_session()

    class DeletingModel(RecordingChatModel):
        """Deletes the chat while 'thinking', like a second browser tab would."""
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            db_session.execute(text("DELETE FROM chat_sessions WHERE id = :id"), {"id": session.id})
            return super()._generate(messages, stop, run_manager, **kwargs)

    service = ChatService(
        frustrated_service,
        LLMService(Settings(), chat_model=DeletingModel(received=[])),
        repository=repo,
        memory=MemoryService(repo, 10),
        monitoring=MonitoringRepository(db_session),
    )
    with pytest.raises(SessionNotFoundError):
        service.send_message(session.id, "hello")
    assert db_session.query(Message).count() == 0
    call = db_session.query(LLMCall).one()               # the tokens it used are still counted
    assert call.status == "ok" and call.total_tokens == 150 and call.message_id is None


def test_reply_accepts_long_assistant_history(frustrated_service):
    llm = LLMService(Settings(), chat_model=RecordingChatModel(received=[]))
    app.dependency_overrides[get_chat_service] = lambda: ChatService(frustrated_service, llm)
    try:
        long_reply = "word " * 2000                      # 10,000 chars: longer than a user message may be
        response = TestClient(app).post("/api/reply", json={
            "message": "and then?", "history": [{"role": "assistant", "content": long_reply}]})
        assert response.status_code == 200
        too_long_user = TestClient(app).post("/api/reply", json={
            "message": "ok", "history": [{"role": "user", "content": long_reply}]})
        assert too_long_user.status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_reply_without_a_question_is_marked_not_retried(db_session):
    repo = ChatRepository(db_session)
    session = repo.create_session()
    reply = Message(role="assistant", content="Orphan reply with no question before it.")
    reply.evaluation = Evaluation(checks={}, auto_score=100.0)
    session.messages.append(reply)
    db_session.commit()

    judge = RecordingChatModel(received=[], reply='{"helpfulness": 5, "tone_match": 5}')
    run = EvaluationService(MonitoringRepository(db_session), LLMService(Settings(), chat_model=judge)).evaluate_pending(5)
    assert (run.evaluated, run.failed, run.remaining) == (0, 1, 0)
    assert judge.received == []                          # no AI call wasted on it


def test_tracebacks_are_redacted_too():
    record = logging.LogRecord("x", logging.ERROR, __file__, 1, "failed", None, None)
    try:
        raise RuntimeError("request failed with api_key=sk-abcdefghijklmnop")
    except RuntimeError:
        import sys
        record.exc_info = sys.exc_info()
    RedactSecretsFilter().filter(record)
    assert "sk-abcdefghijklmnop" not in record.exc_text
    assert "***REDACTED***" in record.exc_text


def test_title_from_one_very_long_word():
    title = make_title("a" * 200)
    assert 0 < len(title) <= 60


@pytest.mark.parametrize("bad_id", ["..%2Fhealth", "x" * 500, "%00"])
def test_odd_session_ids_are_just_not_found(client, bad_id):
    assert client.get(f"/api/sessions/{bad_id}").status_code in (404, 422)


def test_dashboard_and_monitoring_accept_extreme_time_zones(client):
    for tz in (-840, 840):
        assert client.get("/api/dashboard", params={"days": 7, "tz_offset": tz}).status_code == 200
        assert client.get("/api/monitoring", params={"days": 7, "tz_offset": tz}).status_code == 200


def test_monitoring_all_time_with_only_judge_calls(client, db_session):
    db_session.add(LLMCall(kind="judge", status="ok", total_tokens=80))
    db_session.commit()
    body = client.get("/api/monitoring", params={"days": 0}).json()
    assert body["calls"]["total"] == 0 and body["calls"]["judge_tokens"] == 80
