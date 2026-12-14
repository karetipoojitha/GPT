"""Mood check-ins & safety support: the decision rules, the prompt, the chat flow, monitoring counts."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_chat_service, get_llm_service, get_sentiment_service
from app.core.config import Settings
from app.db.database import get_db
from app.main import app
from app.services.chat.chat_service import ChatService
from app.services.chat.llm_service import LLMService
from app.services.chat.prompts import CRISIS_GUIDANCE, build_system_prompt
from app.services.mood.sentiment_service import MoodAnalysis
from app.services.wellbeing.support_service import SupportDecision, decide_support, is_low, mentions_crisis
from tests.fakes import RecordingChatModel


def mood(emotion="Frustrated", sentiment="Negative") -> MoodAnalysis:
    return MoodAnalysis(
        sentiment=sentiment, sentiment_confidence=0.9, sentiment_scores={},
        emotion=emotion, emotion_confidence=0.9, emotion_scores={},
    )


def user(emotion="Sad", sentiment="Negative"):
    return SimpleNamespace(role="user", sentiment=sentiment, emotion=emotion, support_type=None)


def reply(support_type=None):
    return SimpleNamespace(role="assistant", sentiment=None, emotion=None, support_type=support_type)


# ---------- crisis phrases ----------
@pytest.mark.parametrize("text", [
    "I want to kill myself", "sometimes I think about suicide", "I feel suicidal",
    "I just want to end it all", "I want to die", "i dont want to live anymore",
    "I've been self-harming again", "I keep hurting myself", "everyone is better off without me",
    "there's no point in living", "I want to end my life",
])
def test_crisis_phrases_are_detected(text):
    assert mentions_crisis(text)


@pytest.mark.parametrize("text", [
    "This bug is killing me", "kill the process on port 8000", "I'm dying to see the new movie",
    "How do I end a for loop?", "my phone's battery died", "I'm so tired of this exam",
])
def test_everyday_phrases_are_not_crisis(text):
    assert not mentions_crisis(text)


def test_crisis_wins_even_when_the_mood_looks_fine():
    decision = decide_support("lol I want to die", mood("Happy", "Positive"))
    assert decision.kind == "crisis"


# ---------- low-mood streak ----------
def test_confused_is_not_counted_as_low():
    assert is_low("Negative", "Sad") and is_low("Neutral", "Angry") and is_low("Negative", "Neutral")
    assert not is_low("Negative", "Confused") and not is_low("Positive", "Happy")


def test_check_in_after_three_low_messages_in_a_row():
    earlier = [user(), reply(), user("Angry"), reply()]
    decision = decide_support("ugh", mood("Frustrated"), earlier)
    assert decision == SupportDecision(kind="check_in", emotion="Frustrated", streak=3)


def test_no_check_in_before_the_streak_is_long_enough():
    assert decide_support("ugh", mood(), [user(), reply()]).kind is None


def test_a_good_message_breaks_the_streak():
    earlier = [user(), reply(), user("Happy", "Positive"), reply(), user(), reply()]
    assert decide_support("ugh", mood(), earlier).streak == 2


def test_current_message_must_be_low():
    earlier = [user(), reply(), user(), reply()]
    assert decide_support("thanks, fixed!", mood("Happy", "Positive"), earlier).kind is None


def test_check_in_cooldown():
    earlier = [user(), reply("check_in"), user(), reply(), user(), reply()]
    assert decide_support("ugh", mood(), earlier, cooldown=6).kind is None
    # Once the earlier check-in is older than the cooldown, a new one is allowed.
    assert decide_support("ugh", mood(), earlier, cooldown=2).kind == "check_in"


# ---------- prompt ----------
def test_prompt_adds_support_section_only_when_needed():
    assert "Extra support" not in build_system_prompt(mood())
    check_in = build_system_prompt(mood(), SupportDecision(kind="check_in", emotion="Sad"))
    assert "seemed sad for several messages" in check_in
    neutral_negative = build_system_prompt(mood(), SupportDecision(kind="check_in", emotion="Neutral"))
    assert "seemed down" in neutral_negative
    assert CRISIS_GUIDANCE in build_system_prompt(mood(), SupportDecision(kind="crisis"))


# ---------- chat flow ----------
@pytest.fixture
def fake_model():
    return RecordingChatModel(received=[], reply="That sounds really hard. Here's what might help.")


@pytest.fixture
def client(db_session, frustrated_service, fake_model):
    """Every message is read as Frustrated by the fake mood models."""
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_sentiment_service] = lambda: frustrated_service
    app.dependency_overrides[get_llm_service] = lambda: LLMService(Settings(), chat_model=fake_model)
    yield TestClient(app)
    app.dependency_overrides.clear()


def system_prompt(fake_model) -> str:
    return fake_model.received[-1][0].content


def test_chat_checks_in_on_the_third_frustrated_message_then_waits(client, fake_model):
    chat = client.post("/api/sessions").json()["id"]
    kinds = []
    for text in ["it crashed", "still broken", "nothing works", "again", "why"]:
        body = client.post(f"/api/sessions/{chat}/messages", json={"message": text}).json()
        kinds.append(body["assistant_message"]["support_type"])
        if len(kinds) == 3:
            assert "gentle check-in" in system_prompt(fake_model)
    assert kinds == [None, None, "check_in", None, None]      # cooldown: no nagging
    assert "gentle check-in" not in system_prompt(fake_model)

    saved = client.get(f"/api/sessions/{chat}").json()["messages"]
    assert [m["support_type"] for m in saved if m["role"] == "assistant"] == kinds


def test_crisis_message_is_flagged_and_prompted(client, fake_model):
    chat = client.post("/api/sessions").json()["id"]
    body = client.post(f"/api/sessions/{chat}/messages", json={"message": "I want to end it all"}).json()
    assert body["assistant_message"]["support_type"] == "crisis"
    assert CRISIS_GUIDANCE in system_prompt(fake_model)


def test_stateless_reply_also_flags_crisis(client, db_session, frustrated_service, fake_model):
    app.dependency_overrides[get_chat_service] = lambda: ChatService(
        frustrated_service, LLMService(Settings(), chat_model=fake_model)
    )
    crisis = client.post("/api/reply", json={"message": "I don't want to live anymore"}).json()
    normal = client.post("/api/reply", json={"message": "my code is broken"}).json()
    assert crisis["support_type"] == "crisis" and normal["support_type"] is None


def test_monitoring_shows_counts_only(client):
    chat = client.post("/api/sessions").json()["id"]
    for text in ["it crashed", "still broken", "nothing works", "I want to die"]:
        client.post(f"/api/sessions/{chat}/messages", json={"message": text})
    support = client.get("/api/monitoring").json()["support"]
    assert support == {"check_ins": 1, "crisis": 1}


def test_old_database_gets_the_new_column():
    """A database made before this feature gets messages.support_type at startup, data kept."""
    from sqlalchemy import create_engine, inspect, text

    from app.db.database import init_db

    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id VARCHAR(36), "
                          "role VARCHAR(16), content TEXT)"))
        conn.execute(text("INSERT INTO messages (session_id, role, content) VALUES ('s', 'user', 'hi')"))
    init_db(bind=engine)
    assert "support_type" in {c["name"] for c in inspect(engine).get_columns("messages")}
    with engine.connect() as conn:
        assert conn.execute(text("SELECT content FROM messages")).scalar() == "hi"
