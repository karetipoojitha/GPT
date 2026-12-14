"""Daily mood check-in: due logic, the API, and that greetings stay out of monitoring."""
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from app.api.dependencies import get_db, get_llm_service
from app.core.config import Settings
from app.main import app
from app.models.chat import DAILY_CHECKIN, ChatSession, Message
from app.models.monitoring import Evaluation, LLMCall
from app.models.user import User
from app.services.wellbeing.daily_checkin_service import DailyCheckinService, is_due, local_now
from app.services.chat.llm_service import LLMService
from app.services.monitoring.monitoring_backfill import backfill_monitoring
from app.services.mood.sentiment_service import get_sentiment_service
from tests.fakes import StreamingChatModel
from tests.test_streaming import parse_sse

INDIA = -330   # getTimezoneOffset() in India (UTC+5:30)


def utc(hour, minute=0, day=9):
    return datetime(2026, 12, day, hour, minute, tzinfo=timezone.utc)


# ---------- when is a check-in due? ----------
def test_local_time_uses_the_browser_offset():
    assert local_now(INDIA, utc(15, 30)) == datetime(2026, 12, 9, 21, 0)
    assert local_now(300, utc(2)) == datetime(2026, 12, 8, 21, 0)    # New York, previous day


@pytest.mark.parametrize("time, last, local, due", [
    (None, None, datetime(2026, 12, 9, 22, 0), False),            # off
    ("21:00", None, datetime(2026, 12, 9, 20, 59), False),        # too early
    ("21:00", None, datetime(2026, 12, 9, 21, 0), True),          # on the minute
    ("21:00", "2026-12-08", datetime(2026, 12, 9, 23, 0), True),  # yesterday's was done
    ("21:00", "2026-12-09", datetime(2026, 12, 9, 23, 0), False), # today's already made
    ("09:30", None, datetime(2026, 12, 9, 10, 0), True),          # "09:30" < "10:00" as text
    ("21:00", "2026-12-09", datetime(2026, 12, 10, 1, 0), False), # after midnight: not yet 21:00
])
def test_is_due(time, last, local, due):
    assert is_due(time, last, local) is due


def test_only_one_checkin_per_day(db_session, logged_in):
    service = DailyCheckinService(db_session)
    service.set_time(logged_in, "21:00")
    assert service.create_if_due(logged_in, INDIA, now=utc(15, 0)) is None      # 20:30 in India
    first = service.create_if_due(logged_in, INDIA, now=utc(15, 30))           # 21:00
    assert first is not None
    assert service.create_if_due(logged_in, INDIA, now=utc(17, 0)) is None      # later the same day
    assert service.create_if_due(logged_in, INDIA, now=utc(15, 30, day=10)) is not None   # next day
    assert db_session.query(ChatSession).count() == 2


def test_two_tabs_at_once_make_one_checkin(db_session, logged_in):
    service = DailyCheckinService(db_session)
    service.set_time(logged_in, "21:00")
    # The other tab claimed today a moment ago, but this request's user object hasn't seen it.
    db_session.execute(update(User).values(last_checkin_date="2026-12-09"))
    db_session.commit()
    logged_in.last_checkin_date = None
    assert service.create_if_due(logged_in, INDIA, now=utc(16)) is None
    assert db_session.query(ChatSession).count() == 0


# ---------- API ----------
@pytest.fixture
def client(db_session, frustrated_service):
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_sentiment_service] = lambda: frustrated_service
    app.dependency_overrides[get_llm_service] = lambda: LLMService(Settings(), chat_model=StreamingChatModel(received=[]))
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_settings_round_trip(client):
    assert client.get("/api/checkin/settings").json() == {"time": None, "follow_ups": True}     # on by default
    assert client.put("/api/checkin/settings", json={"time": "21:00"}).json() == {"time": "21:00", "follow_ups": True}
    assert client.put("/api/checkin/settings", json={"follow_ups": False}).json() == {"time": "21:00", "follow_ups": False}
    assert client.get("/api/checkin/settings").json() == {"time": "21:00", "follow_ups": False}  # time kept
    assert client.put("/api/checkin/settings", json={"time": None}).json() == {"time": None, "follow_ups": False}


@pytest.mark.parametrize("bad", ["9pm", "24:00", "21:60", "21:0", ""])
def test_invalid_times_are_rejected(client, bad):
    assert client.put("/api/checkin/settings", json={"time": bad}).status_code == 422


def test_today_creates_a_checkin_chat_once(client, db_session):
    # A time that has always passed, so the test doesn't depend on the clock.
    client.put("/api/checkin/settings", json={"time": "00:00"})
    body = client.post("/api/checkin/today", params={"tz_offset": INDIA}).json()
    assert body["session"]["title"].startswith("Daily check-in · ")
    assert body["session"]["message_count"] == 1

    greeting = db_session.query(Message).one()
    assert greeting.role == "assistant" and greeting.support_type == DAILY_CHECKIN
    assert "tester" in greeting.content

    assert client.post("/api/checkin/today", params={"tz_offset": INDIA}).json() == {"session": None}


def test_today_does_nothing_when_off(client, db_session):
    assert client.post("/api/checkin/today").json() == {"session": None}
    assert db_session.query(ChatSession).count() == 0


def test_bad_offset_is_rejected(client):
    assert client.post("/api/checkin/today", params={"tz_offset": 5000}).status_code == 422


def test_answering_a_checkin_works_like_any_chat(client, db_session):
    client.put("/api/checkin/settings", json={"time": "00:00"})
    session = client.post("/api/checkin/today").json()["session"]
    title = session["title"]

    response = client.post(f"/api/sessions/{session['id']}/messages/stream", json={"message": "Rough day at work"})
    done = parse_sse(response.text)[-1][1]
    assert done["user_message"]["emotion"] == "Frustrated"           # on the mood dashboard
    assert done["session"]["title"] == title                         # keeps its check-in title
    assert done["session"]["message_count"] == 3


def test_greetings_stay_out_of_monitoring(client, db_session):
    client.put("/api/checkin/settings", json={"time": "00:00"})
    client.post("/api/checkin/today")

    assert backfill_monitoring(db_session) == 0                       # no fake call log or quality checks
    assert db_session.query(LLMCall).count() == 0
    assert db_session.query(Evaluation).count() == 0
    monitoring = client.get("/api/monitoring", params={"days": 0}).json()
    assert monitoring["quality"]["replies"] == 0 and monitoring["quality"]["pending_judge"] == 0
    assert monitoring["recent"] == []


def test_checkin_needs_login(client):
    from app.api.dependencies import get_current_user

    app.dependency_overrides.pop(get_current_user)
    assert client.get("/api/checkin/settings").status_code == 401
    assert client.post("/api/checkin/today").status_code == 401
