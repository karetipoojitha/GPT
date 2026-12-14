"""Gentle follow-up after a hard day (fake LLM, fixed clock)."""
from datetime import datetime, timedelta, timezone

import pytest

from app.core.config import Settings
from app.core.exceptions import LLMServiceError
from app.db.monitoring import MonitoringRepository
from app.db.chats import ChatRepository
from app.models.chat import FOLLOW_UP, ChatSession, Message
from app.services.wellbeing.daily_checkin_service import FALLBACK_FOLLOW_UP, DailyCheckinService
from app.services.chat.llm_service import LLMService
from app.services.monitoring.monitoring_backfill import backfill_monitoring
from tests.fakes import FailingChatModel, RecordingChatModel

INDIA = -330
OPENER = "Hi tester, yesterday sounded really heavy with work. 💙 How are you feeling today?"


def at(day, hour, minute=0):
    """A moment given in India time, as UTC."""
    return datetime(2026, 12, day, hour, minute, tzinfo=timezone.utc) - timedelta(hours=5, minutes=30)


def say(db, user, sentiment, when, text="it was a tough day"):
    repo = ChatRepository(db)
    chat = repo.create_session(user_id=user.id)
    repo.add_exchange(chat, Message(role="user", content=text, sentiment=sentiment, emotion="Sad", created_at=when),
                      Message(role="assistant", content="I'm here.", created_at=when))


@pytest.fixture
def model():
    return RecordingChatModel(reply=f'"{OPENER}"', received=[])


@pytest.fixture
def service(db_session, model):
    return DailyCheckinService(db_session, LLMService(Settings(), chat_model=model),
                               log_call=MonitoringRepository(db_session).add_call)


def hard_day(db, user, day=8):
    say(db, user, "Negative", at(day, 20), "I'm so stressed about the presentation, I can't sleep")
    say(db, user, "Negative", at(day, 22), "everything went wrong at work")
    say(db, user, "Neutral", at(day, 23))


def test_after_a_hard_day_the_next_morning_opens_with_a_follow_up(db_session, logged_in, service, model):
    hard_day(db_session, logged_in)
    assert service.create_if_due(logged_in, INDIA, now=at(9, 5, 59)) is None        # too early
    chat = service.create_if_due(logged_in, INDIA, now=at(9, 8))
    opener = chat.messages[0]
    assert opener.content == OPENER and opener.support_type == FOLLOW_UP          # quotes stripped
    assert chat.title == "Checking in · 9 Dec"
    sent = model.received[0][-1].content
    assert "presentation" in sent and "<messages>" in sent and "tester" in sent
    assert service.create_if_due(logged_in, INDIA, now=at(9, 21)) is None         # one a day


def test_no_follow_up_after_an_ok_day_or_one_sad_message(db_session, logged_in, service, model):
    say(db_session, logged_in, "Negative", at(8, 20))
    assert service.create_if_due(logged_in, INDIA, now=at(9, 9)) is None           # only one message
    say(db_session, logged_in, "Positive", at(8, 21))
    say(db_session, logged_in, "Positive", at(8, 22))
    assert service.create_if_due(logged_in, INDIA, now=at(9, 10)) is None          # mostly fine
    assert model.received == []


def test_no_follow_up_once_the_user_is_already_talking_today(db_session, logged_in, service):
    hard_day(db_session, logged_in)
    say(db_session, logged_in, "Positive", at(9, 7), "feeling better this morning")
    assert service.create_if_due(logged_in, INDIA, now=at(9, 9)) is None


def test_follow_ups_can_be_turned_off(db_session, logged_in, service):
    hard_day(db_session, logged_in)
    service.set_follow_ups(logged_in, False)
    assert service.create_if_due(logged_in, INDIA, now=at(9, 9)) is None


def test_a_follow_up_replaces_that_days_check_in(db_session, logged_in, service):
    hard_day(db_session, logged_in)
    service.set_time(logged_in, "21:00")
    assert service.create_if_due(logged_in, INDIA, now=at(9, 9)).messages[0].support_type == FOLLOW_UP
    assert service.create_if_due(logged_in, INDIA, now=at(9, 21, 30)) is None      # no second chat
    assert db_session.query(ChatSession).count() == 4                              # 3 old chats + 1


def test_if_the_ai_fails_a_plain_follow_up_is_used(db_session, logged_in):
    hard_day(db_session, logged_in)
    broken = LLMService(Settings(), chat_model=FailingChatModel(error=LLMServiceError("busy", 429)))
    service = DailyCheckinService(db_session, broken, log_call=MonitoringRepository(db_session).add_call)
    chat = service.create_if_due(logged_in, INDIA, now=at(9, 9))
    assert chat.messages[0].content == FALLBACK_FOLLOW_UP.format(name="tester")
    assert [(c.kind, c.status) for c in MonitoringRepository(db_session).calls(None)] == [("followup", "error")]


def test_follow_ups_are_not_graded_as_replies(db_session, logged_in, service):
    hard_day(db_session, logged_in)
    chat = service.create_if_due(logged_in, INDIA, now=at(9, 9))
    backfill_monitoring(db_session)
    graded = {r.id for r in MonitoringRepository(db_session).replies(None)}
    assert chat.messages[0].id not in graded
