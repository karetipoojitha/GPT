"""Phase 7 tests: call log, quality checks, feedback, AI judge, monitoring summary."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_llm_service, get_sentiment_service
from app.core.config import Settings
from app.db.database import get_db
from app.db.monitoring import MonitoringRepository
from app.main import app
from app.models.chat import Message
from app.models.monitoring import Evaluation, LLMCall
from app.services.monitoring.evaluation_service import EvaluationService, parse_verdict
from app.services.chat.llm_service import LLMService
from app.services.monitoring.monitoring_backfill import backfill_monitoring
from app.services.monitoring.monitoring_service import MonitoringService, percentile
from app.services.monitoring.quality_checks import auto_score, run_checks
from tests.fakes import FailingChatModel, RecordingChatModel

GOOD_ANSWER = "A decorator wraps a function so you can add extra behaviour without changing it."


@pytest.fixture
def fake_model():
    return RecordingChatModel(received=[], reply=GOOD_ANSWER)


@pytest.fixture
def client(db_session, frustrated_service, fake_model):
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_sentiment_service] = lambda: frustrated_service
    app.dependency_overrides[get_llm_service] = lambda: LLMService(Settings(), chat_model=fake_model)
    yield TestClient(app)
    app.dependency_overrides.clear()


def send(client, text="It keeps crashing!"):
    session = client.post("/api/sessions").json()
    response = client.post(f"/api/sessions/{session['id']}/messages", json={"message": text})
    assert response.status_code == 200
    return response.json()


# ---------- quality checks ----------
def test_good_answer_passes_every_check():
    checks = run_checks(GOOD_ANSWER, "stop")
    assert all(checks.values())
    assert auto_score(checks) == 100.0


@pytest.mark.parametrize(
    ("text", "finish", "failed"),
    [
        ("ok", "stop", "not_empty"),
        (GOOD_ANSWER, "length", "not_truncated"),
        ("Here you go:\n```python\nprint('hi')\n```", "stop", "no_code"),
        ("Try this:\ndef add(a, b):\n    return a + b\n", "stop", "no_code"),
        ("Your message was analysed as frustrated, so here is some help.", "stop", "no_analysis_leak"),
    ],
)
def test_each_check_catches_its_problem(text, finish, failed):
    checks = run_checks(text, finish)
    assert checks[failed] is False
    assert auto_score(checks) == 75.0


def test_code_is_fine_when_the_user_asked_for_it():
    reply = "Here you go:\n```python\nprint(2 + 3)\n```"
    assert run_checks(reply, "stop", question="write a code for adding two numbers in python")["no_code"] is True
    assert run_checks(reply, "stop", question="what is a decorator?")["no_code"] is False


def test_plain_words_about_code_are_not_flagged():
    text = "In Python you define a function, then return a value from it. If it fails, check the input."
    assert run_checks(text)["no_code"] is True


# ---------- call log ----------
def test_sending_a_message_logs_the_call_and_checks_quality(client, db_session):
    body = send(client)
    call = db_session.query(LLMCall).one()
    assert (call.kind, call.status, call.emotion) == ("chat", "ok", "Frustrated")
    assert call.message_id == body["assistant_message"]["id"]
    assert call.total_tokens == 150
    evaluation = db_session.query(Evaluation).one()
    assert evaluation.auto_score == 100.0
    assert evaluation.judged_at is None


def test_failed_llm_call_is_logged_as_an_error(client, db_session):
    app.dependency_overrides[get_llm_service] = lambda: LLMService(
        Settings(), chat_model=FailingChatModel(error=RuntimeError("down"))
    )
    session = client.post("/api/sessions").json()
    response = client.post(f"/api/sessions/{session['id']}/messages", json={"message": "hi"})
    assert response.status_code == 502
    call = db_session.query(LLMCall).one()
    assert (call.status, call.error_type, call.http_status) == ("error", "RuntimeError", 502)
    assert db_session.query(Message).count() == 0      # still nothing half-saved


def test_deleting_a_chat_keeps_the_call_log(client, db_session):
    body = send(client)
    client.delete(f"/api/sessions/{body['session']['id']}")
    call = db_session.query(LLMCall).one()
    assert call.message_id is None                     # link cleared, history kept
    assert db_session.query(Evaluation).count() == 0   # evaluation went with the message


# ---------- feedback ----------
def test_feedback_can_be_set_changed_and_removed(client):
    body = send(client)
    reply_id = body["assistant_message"]["id"]
    session_id = body["session"]["id"]

    r = client.put(f"/api/messages/{reply_id}/feedback", json={"rating": -1, "comment": "  too long  "})
    assert r.json() == {"message_id": reply_id, "rating": -1, "comment": "too long"}
    client.put(f"/api/messages/{reply_id}/feedback", json={"rating": 1})
    messages = client.get(f"/api/sessions/{session_id}").json()["messages"]
    assert messages[1]["rating"] == 1                  # shown again when the chat reloads

    assert client.delete(f"/api/messages/{reply_id}/feedback").status_code == 204
    assert client.get(f"/api/sessions/{session_id}").json()["messages"][1]["rating"] is None


def test_feedback_errors(client):
    body = send(client)
    user_id = body["user_message"]["id"]
    reply_id = body["assistant_message"]["id"]
    assert client.put(f"/api/messages/{user_id}/feedback", json={"rating": 1}).status_code == 400
    assert client.put("/api/messages/99999/feedback", json={"rating": 1}).status_code == 404
    assert client.put(f"/api/messages/{reply_id}/feedback", json={"rating": 5}).status_code == 422


# ---------- AI judge ----------
def test_parse_verdict_handles_extra_text_and_fences():
    verdict = parse_verdict('Sure!\n```json\n{"helpfulness": 4, "tone_match": 5, "reason": "Clear"}\n```')
    assert (verdict.helpfulness, verdict.tone_match, verdict.reason) == (4, 5, "Clear")
    with pytest.raises(Exception):
        parse_verdict('{"helpfulness": 9, "tone_match": 1}')


def test_evaluate_saves_judge_scores(client, db_session):
    send(client)
    judge = RecordingChatModel(received=[], reply='{"helpfulness": 4, "tone_match": 5, "reason": "Calm and clear"}')
    app.dependency_overrides[get_llm_service] = lambda: LLMService(Settings(), chat_model=judge)

    r = client.post("/api/monitoring/evaluate", params={"limit": 5})
    assert r.json() == {"evaluated": 1, "failed": 0, "remaining": 0, "error": None}
    evaluation = db_session.query(Evaluation).one()
    assert (evaluation.helpfulness, evaluation.tone_match) == (4, 5)
    # The judge saw the user's mood, question and the reply.
    prompt = judge.received[0][1].content
    assert "Frustrated" in prompt and "It keeps crashing!" in prompt and GOOD_ANSWER in prompt
    assert db_session.query(LLMCall).filter_by(kind="judge").count() == 1


def test_evaluate_counts_unreadable_judge_replies_as_failed(client):
    send(client)
    judge = RecordingChatModel(received=[], reply="I think it was fine.")
    app.dependency_overrides[get_llm_service] = lambda: LLMService(Settings(), chat_model=judge)
    r = client.post("/api/monitoring/evaluate").json()
    # Marked as tried, so the next click doesn't pay to judge it again.
    assert (r["evaluated"], r["failed"], r["remaining"]) == (0, 1, 0)
    assert client.post("/api/monitoring/evaluate").json()["evaluated"] == 0
    assert len(judge.received) == 1
    body = client.get("/api/monitoring").json()
    assert body["quality"]["judged"] == 0               # no scores, so not counted as judged
    assert "couldn't be read" in body["recent"][0]["judge_reason"]


def test_evaluate_stops_and_reports_when_the_llm_fails(client):
    send(client)
    send(client)
    app.dependency_overrides[get_llm_service] = lambda: LLMService(
        Settings(), chat_model=FailingChatModel(error=RuntimeError("down"))
    )
    r = client.post("/api/monitoring/evaluate").json()
    assert r["evaluated"] == 0 and r["failed"] == 1 and r["remaining"] == 2
    assert r["error"]


# ---------- monitoring summary ----------
def test_percentile():
    assert percentile([], 95) is None
    assert percentile([100, 200, 300, 400], 50) == 200
    assert percentile(list(range(1, 101)), 95) == 95


def test_summary_numbers(client, db_session):
    first = send(client)
    send(client)
    db_session.add(LLMCall(kind="chat", status="error", error_type="RateLimitError", http_status=429))
    db_session.commit()
    client.put(f"/api/messages/{first['assistant_message']['id']}/feedback", json={"rating": 1, "comment": "great"})

    body = client.get("/api/monitoring", params={"days": 7, "tz_offset": -330}).json()

    assert body["calls"]["total"] == 3
    assert body["calls"]["errors"] == 1
    assert body["calls"]["error_rate"] == round(1 / 3, 3)
    assert body["calls"]["total_tokens"] == 300
    assert body["errors_by_type"][0]["error_type"] == "RateLimitError"
    assert body["feedback"]["up"] == 1 and body["feedback"]["satisfaction"] == 1.0
    assert body["feedback"]["rated_share"] == 0.5
    assert body["feedback"]["recent_comments"][0]["comment"] == "great"
    assert body["quality"]["avg_auto_score"] == 100.0
    assert body["quality"]["pending_judge"] == 2
    assert body["by_emotion"][0]["emotion"] == "Frustrated"
    assert len(body["daily"]) == 7 and body["daily"][-1]["calls"] == 3
    assert body["recent"][0]["rating"] is None and body["recent"][1]["rating"] == 1


def test_summary_of_empty_database(db_session):
    result = MonitoringService(MonitoringRepository(db_session)).summary(days=None)
    assert result.calls.total == 0
    assert result.calls.p95_latency_ms is None
    assert result.daily == []


def test_old_calls_are_outside_the_period(db_session):
    old = datetime.now(timezone.utc) - timedelta(days=20)
    db_session.add(LLMCall(kind="chat", status="ok", latency_ms=500, created_at=old))
    db_session.commit()
    service = MonitoringService(MonitoringRepository(db_session))
    assert service.summary(days=7).calls.total == 0
    assert service.summary(days=30).calls.total == 1


# ---------- backfill ----------
def test_backfill_adds_rows_for_old_replies_once(db_session):
    from app.db.chats import ChatRepository

    repo = ChatRepository(db_session)
    session = repo.create_session()
    repo.add_exchange(
        session,
        Message(role="user", content="hi", sentiment="Neutral", emotion="Confused"),
        Message(role="assistant", content="```print(1)```", latency_ms=900, total_tokens=40),
    )
    assert backfill_monitoring(db_session) == 1
    assert backfill_monitoring(db_session) == 0        # safe to run at every startup
    call = db_session.query(LLMCall).one()
    assert (call.emotion, call.latency_ms) == ("Confused", 900)
    assert db_session.query(Evaluation).one().checks["no_code"] is False
