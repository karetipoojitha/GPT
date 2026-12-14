"""Dependency providers: how routes get their services.

FastAPI calls these for each request (`Depends(...)`). Keeping them in the API
layer means services stay plain Python with no FastAPI imports. Tests replace
them with `app.dependency_overrides[...]` to inject fakes.
"""
from functools import lru_cache

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.database import get_db
from app.core.exceptions import ForbiddenError, NotAuthenticatedError
from app.db.monitoring import MonitoringRepository
from app.db.chats import ChatRepository
from app.db.users import UserRepository
from app.models.user import AuthSession, User
from app.services.auth_service import AuthService
from app.services.chat.chat_service import ChatService
from app.services.readers.link_reader import LinkReader
from app.services.readers.speech_service import SpeechService
from app.services.readers.vision_service import VisionService
from app.services.chat.llm_service import LLMService
from app.services.chat.memory_service import MemoryService
from app.services.mood.sentiment_service import SentimentService, get_sentiment_service

__all__ = [
    "get_db",
    "get_sentiment_service",
    "get_llm_service",
    "get_chat_repository",
    "get_chat_service",
    "get_session_chat_service",
    "get_link_reader",
    "get_vision_service",
    "get_speech_service",
    "get_monitoring_repository",
    "get_auth_service",
    "get_current_session",
    "get_current_user",
    "get_admin_user",
    "SESSION_COOKIE",
]

# The browser sends this cookie with every request after login (HttpOnly: invisible to JavaScript).
SESSION_COOKIE = "moodgpt_session"


@lru_cache
def get_llm_service() -> LLMService:
    """One shared LLMService (and LLM client) for the whole app."""
    return LLMService(get_settings())


@lru_cache
def get_link_reader() -> LinkReader | None:
    """Reads links in messages (None when LINK_READER_ENABLED=false)."""
    s = get_settings()
    if not s.link_reader_enabled:
        return None
    return LinkReader(
        max_chars=s.link_max_chars, max_bytes=s.link_max_bytes,
        timeout=s.link_timeout_seconds, max_links=s.link_max_per_message,
    )


@lru_cache
def get_speech_service() -> SpeechService | None:
    """Turns recordings into text with TRANSCRIBE_MODEL (None when it's empty)."""
    settings = get_settings()
    return SpeechService(settings) if settings.transcribe_model else None


@lru_cache
def get_vision_service() -> VisionService | None:
    """Reads pictures with VISION_MODEL (None when it's empty). One shared model client."""
    settings = get_settings()
    return VisionService(settings) if settings.vision_model else None


def get_chat_repository(db: Session = Depends(get_db)) -> ChatRepository:
    return ChatRepository(db)


def get_auth_service(db: Session = Depends(get_db)) -> AuthService:
    return AuthService(UserRepository(db), get_settings())


def get_current_session(request: Request, auth: AuthService = Depends(get_auth_service)) -> AuthSession:
    """The login session for this request's cookie, or 401 Not authenticated."""
    found = auth.user_for_token(request.cookies.get(SESSION_COOKIE))
    if found is None:
        raise NotAuthenticatedError()
    return found[1]


def get_current_user(auth_session: AuthSession = Depends(get_current_session)) -> User:
    """Add `user: User = Depends(get_current_user)` to a route to require login."""
    return auth_session.user


def get_admin_user(user: User = Depends(get_current_user)) -> User:
    """Like get_current_user, but only for admins (403 otherwise)."""
    if not user.is_admin:
        raise ForbiddenError()
    return user


def get_monitoring_repository(db: Session = Depends(get_db)) -> MonitoringRepository:
    return MonitoringRepository(db)


def get_request_vision(
    vision: VisionService | None = Depends(get_vision_service),
    monitoring: MonitoringRepository = Depends(get_monitoring_repository),
) -> VisionService | None:
    """The vision service for this request, logging its calls for the monitoring page."""
    return vision.with_log(monitoring.add_call) if vision is not None else None


def get_request_speech(
    speech: SpeechService | None = Depends(get_speech_service),
    monitoring: MonitoringRepository = Depends(get_monitoring_repository),
) -> SpeechService | None:
    """The speech service for this request, logging its calls for the monitoring page."""
    return speech.with_log(monitoring.add_call) if speech is not None else None


def get_chat_service(
    sentiment: SentimentService = Depends(get_sentiment_service),
    llm: LLMService = Depends(get_llm_service),
) -> ChatService:
    """Stateless chat (no database), used by POST /api/reply."""
    return ChatService(sentiment, llm)


def get_session_chat_service(
    sentiment: SentimentService = Depends(get_sentiment_service),
    llm: LLMService = Depends(get_llm_service),
    repo: ChatRepository = Depends(get_chat_repository),
    monitoring: MonitoringRepository = Depends(get_monitoring_repository),
    links: LinkReader | None = Depends(get_link_reader),
    vision: VisionService | None = Depends(get_request_vision),
) -> ChatService:
    """Chat with saved sessions, database-backed memory, the monitoring call log and link reading."""
    settings = get_settings()
    memory = MemoryService(repo, settings.memory_window)
    return ChatService(
        sentiment, llm, repository=repo, memory=memory, monitoring=monitoring,
        check_in_streak=settings.check_in_streak, check_in_cooldown=settings.check_in_cooldown,
        links=links, link_memory_window=settings.link_memory_window, content_max_chars=settings.link_max_chars,
        vision=vision,
    )
