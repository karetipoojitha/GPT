"""Shared test fixtures.

- Fake classifiers return fixed probabilities so service/API tests are fast and
  deterministic. The real models are exercised in test_models_integration.py.
- db_session gives each test a fresh in-memory SQLite database, so tests never
  touch the real data/moodgpt.db file.
"""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.database import init_db
from app.models.user import User
from app.services.mood.sentiment_service import SentimentService


class FakeClassifier:
    def __init__(self, scores: dict[str, float]) -> None:
        self.scores = scores
        self.calls: list[str] = []

    def predict(self, text: str) -> dict[str, float]:
        self.calls.append(text)
        return self.scores


@pytest.fixture
def frustrated_service() -> SentimentService:
    """A service whose fake models say: negative + annoyance (Frustrated)."""
    service = SentimentService()
    service.set_classifiers(
        FakeClassifier({"negative": 0.90, "neutral": 0.08, "positive": 0.02}),
        FakeClassifier({"annoyance": 0.70, "anger": 0.20, "neutral": 0.05, "joy": 0.01}),
    )
    return service


@pytest.fixture(autouse=True)
def logged_in(request):
    """Most tests are about features, not login, so they run as a logged-in admin.

    The API's login check (get_current_user) is replaced by this user. Tests of login
    itself are marked @pytest.mark.no_auto_login and use real cookies instead.
    """
    if request.node.get_closest_marker("no_auto_login"):
        yield None
        return
    from app.api.dependencies import get_current_user
    from app.main import app

    if "db_session" in request.fixturenames:
        db = request.getfixturevalue("db_session")
        user = User(username="tester", password_hash="not-used", is_admin=True)
        db.add(user)
        db.commit()
    else:
        user = User(id=1, username="tester", password_hash="not-used", is_admin=True)
    app.dependency_overrides[get_current_user] = lambda: user
    yield user
    app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture
def db_session():
    """A fresh in-memory SQLite database per test."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,   # one shared connection, so every session sees the same DB
    )
    init_db(bind=engine)
    db = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)()
    yield db
    db.close()
    engine.dispose()


@pytest.fixture(autouse=True)
def no_real_vision():
    """Tests never call the real vision or speech models; their own tests use fakes."""
    from app.api.dependencies import get_speech_service, get_vision_service
    from app.main import app

    app.dependency_overrides[get_vision_service] = lambda: None
    app.dependency_overrides[get_speech_service] = lambda: None
    yield
    app.dependency_overrides.pop(get_vision_service, None)
    app.dependency_overrides.pop(get_speech_service, None)
