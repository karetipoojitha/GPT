"""Dashboard tests: the counting logic (service) and the HTTP endpoint (API)."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.db.database import get_db
from app.db.repositories import ChatRepository
from app.main import app
from app.models.chat import Message
from app.services.dashboard_service import DashboardService

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


def add_mood(repo, session, sentiment, emotion, when):
    """Save one user message (with a mood) and its reply at a given time."""
    repo.add_exchange(
        session,
        Message(role="user", content="hi", sentiment=sentiment, emotion=emotion, created_at=when),
        Message(role="assistant", content="hello", created_at=when),
    )


@pytest.fixture
def repo(db_session):
    return ChatRepository(db_session)


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_db] = lambda: db_session
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_empty_database_gives_zeros_not_errors(repo):
    result = DashboardService(repo).summary(days=7, now=NOW)
    assert result.total_messages == 0
    assert result.mood_score is None
    assert result.top_emotion is None
    assert len(result.daily) == 7                      # every day present, all zero
    assert all(d.total == 0 for d in result.daily)
    assert result.sentiment_counts == {"Positive": 0, "Neutral": 0, "Negative": 0}


def test_counts_scores_and_top_emotion(repo):
    work = repo.create_session("Work")
    add_mood(repo, work, "Positive", "Happy", NOW - timedelta(hours=1))
    add_mood(repo, work, "Positive", "Happy", NOW - timedelta(hours=2))
    add_mood(repo, work, "Negative", "Frustrated", NOW - timedelta(days=1))
    add_mood(repo, work, "Neutral", "Neutral", NOW - timedelta(days=2))

    result = DashboardService(repo).summary(days=7, now=NOW)

    assert result.total_messages == 4                  # assistant replies are not counted
    assert result.total_sessions == 1
    assert result.sentiment_counts == {"Positive": 2, "Neutral": 1, "Negative": 1}
    assert result.emotion_counts["Happy"] == 2
    assert result.top_emotion == "Happy"
    assert result.mood_score == 0.25                   # (2 - 1) / 4
    assert result.positive_share == 0.5
    assert result.daily[-1].positive == 2              # today
    assert result.sessions[0].title == "Work"


def test_old_messages_fall_into_the_previous_period(repo):
    chat = repo.create_session()
    add_mood(repo, chat, "Positive", "Happy", NOW - timedelta(days=1))      # this week
    add_mood(repo, chat, "Negative", "Sad", NOW - timedelta(days=9))        # week before
    add_mood(repo, chat, "Negative", "Sad", NOW - timedelta(days=30))       # too old for either

    result = DashboardService(repo).summary(days=7, now=NOW)

    assert result.total_messages == 1
    assert result.mood_score == 1.0
    assert result.previous_mood_score == -1.0


def test_all_time_starts_at_the_first_message(repo):
    chat = repo.create_session()
    add_mood(repo, chat, "Neutral", "Confused", NOW - timedelta(days=40))
    result = DashboardService(repo).summary(days=None, now=NOW)
    assert result.start == (NOW - timedelta(days=40)).date()
    assert len(result.daily) == 41
    assert result.previous_mood_score is None


def test_days_are_counted_in_the_users_time_zone(repo):
    chat = repo.create_session()
    # 20:00 UTC on Dec 7 is already 01:30 on Dec 8 in India (UTC+5:30).
    add_mood(repo, chat, "Positive", "Happy", datetime(2026, 12, 7, 20, 0, tzinfo=timezone.utc))

    utc = DashboardService(repo).summary(days=7, now=NOW)
    india = DashboardService(repo).summary(days=7, tz_offset_minutes=-330, now=NOW)

    assert utc.daily[-2].positive == 1                 # Dec 7 in UTC
    assert india.daily[-1].positive == 1               # Dec 8 in India


def test_filter_by_session(repo):
    a, b = repo.create_session("A"), repo.create_session("B")
    add_mood(repo, a, "Positive", "Happy", NOW)
    add_mood(repo, b, "Negative", "Angry", NOW)
    result = DashboardService(repo).summary(days=7, session_id=b.id, now=NOW)
    assert result.total_messages == 1
    assert result.top_emotion == "Angry"
    assert [s.title for s in result.sessions] == ["B"]


def test_api_returns_dashboard(client, repo, logged_in):
    chat = repo.create_session("Hello", user_id=logged_in.id)
    add_mood(repo, chat, "Positive", "Happy", datetime.now(timezone.utc))
    response = client.get("/api/dashboard", params={"days": 30, "tz_offset": -330})
    assert response.status_code == 200
    body = response.json()
    assert body["total_messages"] == 1
    assert len(body["daily"]) == 30
    assert body["sessions"][0]["title"] == "Hello"


def test_api_all_time_with_days_zero(client):
    response = client.get("/api/dashboard", params={"days": 0})
    assert response.status_code == 200
    assert response.json()["days"] is None


@pytest.mark.parametrize("params", [{"days": -1}, {"days": 999}, {"tz_offset": 5000}])
def test_api_rejects_bad_parameters(client, params):
    assert client.get("/api/dashboard", params=params).status_code == 422


def test_api_unknown_session_is_404(client):
    assert client.get("/api/dashboard", params={"session_id": "nope"}).status_code == 404
