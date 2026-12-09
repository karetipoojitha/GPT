"""Chat orchestration: the full "mood-aware reply" flow.

Stateless (Phase 3):          respond(message, history)
Persistent sessions (Phase 4): send_message(session_id, message)

    load session ─► memory (last N messages from SQLite)
                         │
    message ─► sentiment/emotion ─► LLM (system prompt + memory + message)
                                         │
                       save user message (with mood) + reply (with metrics)
                       + call log entry + automatic quality checks (Phase 7)

A failed LLM call is also written to the call log, so the monitoring page can
show error rates, before the error is passed on to the user.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

from app.core.exceptions import LLMNotConfiguredError, LLMServiceError, SessionNotFoundError
from app.db.database import utcnow
from app.db.monitoring_repository import MonitoringRepository
from app.db.repositories import ChatRepository
from app.models.chat import DEFAULT_TITLE, ChatSession, Message
from app.models.monitoring import Evaluation, LLMCall
from app.services.evaluation_service import error_call
from app.services.llm_service import ChatTurn, LLMReply, LLMService
from app.services.memory_service import MemoryService
from app.services.quality_checks import auto_score, run_checks
from app.services.sentiment_service import MoodAnalysis, SentimentService
from app.services.support_service import decide_support

TITLE_MAX_LENGTH = 60


@dataclass
class ChatResult:
    mood: MoodAnalysis
    reply: LLMReply
    support_type: str | None = None   # "crisis" when helpline numbers should be shown


@dataclass
class ExchangeResult:
    session: ChatSession
    user_message: Message
    assistant_message: Message


def make_title(message: str) -> str:
    """Use the start of the first message as the chat's title."""
    title = " ".join(message.split())          # collapse newlines/extra spaces
    if len(title) > TITLE_MAX_LENGTH:
        title = title[: TITLE_MAX_LENGTH - 1].rsplit(" ", 1)[0] + "…"
    return title


class ChatService:
    def __init__(
        self,
        sentiment: SentimentService,
        llm: LLMService,
        repository: ChatRepository | None = None,
        memory: MemoryService | None = None,
        monitoring: MonitoringRepository | None = None,
        check_in_streak: int = 3,
        check_in_cooldown: int = 6,
    ) -> None:
        self._sentiment = sentiment
        self._llm = llm
        self._repo = repository
        self._memory = memory
        self._monitoring = monitoring
        self._check_in_streak = check_in_streak
        self._check_in_cooldown = check_in_cooldown

    def respond(self, message: str, history: list[ChatTurn] | None = None) -> ChatResult:
        """Stateless reply: nothing is saved."""
        # 1. Understand how the user feels (Hugging Face models).
        mood = self._sentiment.analyze(message)
        # 2. Safety first. (Check-ins need the saved moods of earlier messages, so only
        #    the crisis check applies here.)
        support = decide_support(message, mood)
        # 3. Generate a reply adapted to that mood (LangChain + LLM).
        reply = self._llm.generate_reply(message, mood, history, support)
        return ChatResult(mood=mood, reply=reply, support_type=support.kind)

    def send_message(self, session_id: str, message: str, user_id: int | None = None) -> ExchangeResult:
        """Reply inside a saved chat session, using its stored history as memory.

        With user_id, the chat must belong to that user (otherwise: not found).
        """
        session = self._repo.get_session(session_id, user_id)
        if session is None:
            raise SessionNotFoundError(session_id)

        sent_at = utcnow()
        # Memory is loaded BEFORE saving the new message, so it holds only earlier turns.
        history = self._memory.get_history(session_id)

        mood = self._sentiment.analyze(message)
        # Look at how the user has felt over the last few messages (moods are saved with
        # each message): a check-in after a low streak, or crisis support.
        earlier = self._repo.recent_messages(session_id, self._check_in_cooldown * 2 + self._check_in_streak)
        support = decide_support(message, mood, earlier, self._check_in_streak, self._check_in_cooldown)
        try:
            reply = self._llm.generate_reply(message, mood, history, support)
        except (LLMServiceError, LLMNotConfiguredError) as exc:
            if self._monitoring is not None:
                self._monitoring.add_call(error_call(exc, "chat", session_id=session_id, emotion=mood.emotion))
            raise

        # Only saved after the LLM succeeds: a failed attempt leaves no
        # half-finished exchange, and the user can simply retry.
        user_msg = Message(role="user", content=message, created_at=sent_at, **asdict(mood))
        assistant_msg = Message(
            role="assistant",
            content=reply.content,
            latency_ms=reply.latency_ms,
            prompt_tokens=reply.prompt_tokens,
            completion_tokens=reply.completion_tokens,
            total_tokens=reply.total_tokens,
            model=reply.model,
            support_type=support.kind,
        )
        checks =run_checks(reply.content, reply.finish_reason, question=message)
        assistant_msg.evaluation = Evaluation(checks=checks, auto_score=auto_score(checks))
        call = LLMCall(
            kind="chat", status="ok", session_id=session_id, message=assistant_msg, emotion=mood.emotion,
            model=reply.model, latency_ms=reply.latency_ms, prompt_tokens=reply.prompt_tokens,
            completion_tokens=reply.completion_tokens, total_tokens=reply.total_tokens,
            finish_reason=reply.finish_reason,
        )
        if session.title == DEFAULT_TITLE and not history:
            session.title = make_title(message)
        try:
            self._repo.add_exchange(session, user_msg, assistant_msg, extras=[call])
        except SessionNotFoundError:
            # The chat was deleted mid-reply: nothing to save it into. The LLM call
            # still happened (and used tokens), so keep it in the log, unlinked.
            if self._monitoring is not None:
                self._monitoring.add_call(LLMCall(
                    kind="chat", status="ok", session_id=session_id, emotion=mood.emotion,
                    model=reply.model, latency_ms=reply.latency_ms, prompt_tokens=reply.prompt_tokens,
                    completion_tokens=reply.completion_tokens, total_tokens=reply.total_tokens,
                    finish_reason=reply.finish_reason,
                ))
            raise
        return ExchangeResult(session=session, user_message=user_msg, assistant_message=assistant_msg)
