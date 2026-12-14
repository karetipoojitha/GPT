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

stream_message() is the same flow, but as a generator that hands out the mood
first, then the reply's text as the model writes it, then the saved exchange.
Both versions share _prepare() (everything before the LLM) and _save()
(everything after it), so they can't drift apart.

Links in a message (web pages, PDFs, YouTube) are read by link_reader after the
mood is known; their text goes to the LLM with the message and is saved with it.

stream_redo() redoes the chat's latest exchange: the same message again
(regenerate) or a corrected one (edit and resend). The old exchange is only
deleted when the new one is saved, in the same transaction.
"""
from __future__ import annotations

import logging
from collections.abc import Generator
from dataclasses import asdict, dataclass, field
from datetime import datetime

from app.core.exceptions import ConflictError, LLMNotConfiguredError, LLMServiceError, SessionNotFoundError
from app.db.database import utcnow
from app.db.monitoring import MonitoringRepository
from app.db.chats import ChatRepository
from app.models.chat import DEFAULT_TITLE, ChatSession, Message
from app.models.monitoring import Evaluation, LLMCall
from app.services.monitoring.evaluation_service import error_call
from app.services.readers.link_reader import LinkContent, LinkReader, find_links, shorten, strip_links
from app.services.chat.llm_service import ChatTurn, LLMReply, LLMService
from app.services.chat.memory_service import MemoryService
from app.services.monitoring.quality_checks import auto_score, run_checks
from app.services.mood.sentiment_service import MoodAnalysis, SentimentService
from app.services.wellbeing.support_service import SupportDecision, decide_support

logger = logging.getLogger(__name__)

TITLE_MAX_LENGTH = 60
# With linked content in the prompt, earlier AI replies in memory are cut to this length.
LINK_MEMORY_REPLY_CHARS = 1_500


@dataclass
class ChatResult:
    mood: MoodAnalysis
    reply: LLMReply
    support_type: str | None = None   # "crisis" when helpline numbers should be shown


@dataclass
class PreparedTurn:
    """Everything worked out before the LLM is called."""

    session: ChatSession
    message: str
    sent_at: datetime
    history: list[ChatTurn]
    mood: MoodAnalysis
    support: SupportDecision
    replaces: list[Message] = field(default_factory=list)   # the exchange being redone, if any
    files: list[LinkContent] = field(default_factory=list)  # files attached to the message (already read)
    links: list[LinkContent] = field(default_factory=list)  # files + what was read from links, sent to the AI

    @property
    def link_dicts(self) -> list[dict] | None:
        return [link.to_dict() for link in self.links] or None


@dataclass
class ReadingLinks:
    """Streamed while the message's links are being read (it can take a few seconds)."""

    count: int


@dataclass
class ExchangeResult:
    session: ChatSession
    user_message: Message
    assistant_message: Message


def fit(content: LinkContent, limit: int) -> LinkContent:
    """Cut content to a smaller share of the budget (when it's sent with other files or links)."""
    if len(content.text) <= limit:
        return content
    text, _ = shorten(content.text, limit)
    note = content.note or ""
    if "first part" not in note:
        note = f"{note} Only the first part was read.".strip()
    return LinkContent(content.url, content.kind, content.title, text, True, note, content.source)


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
        links: LinkReader | None = None,
        link_memory_window: int = 4,
        content_max_chars: int = 12_000,
        vision=None,      # a VisionService, for PDF links without text and image links
    ) -> None:
        self._sentiment = sentiment
        self._llm = llm
        self._repo = repository
        self._memory = memory
        self._monitoring = monitoring
        self._check_in_streak = check_in_streak
        self._check_in_cooldown = check_in_cooldown
        self._links = links
        self._link_memory_window = link_memory_window
        self._content_max_chars = content_max_chars
        self._vision = vision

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

    def send_message(
        self, session_id: str, message: str, user_id: int | None = None, files: list[LinkContent] | None = None,
    ) -> ExchangeResult:
        """Reply inside a saved chat session, using its stored history as memory.

        With user_id, the chat must belong to that user (otherwise: not found).
        """
        turn = self._prepare(session_id, message, user_id, files=files)
        self._read_links(turn)
        try:
            try:
                reply = self._llm.generate_reply(message, turn.mood, turn.history, turn.support, turn.link_dicts)
            except LLMServiceError as exc:
                if not (exc.status_code == 413 and self._shrink(turn)):
                    raise
                reply = self._llm.generate_reply(message, turn.mood, turn.history, turn.support, turn.link_dicts)
        except (LLMServiceError, LLMNotConfiguredError) as exc:
            self._log_failure(exc, turn)
            raise
        return self._save(turn, reply)

    def stream_message(
        self, session_id: str, message: str, user_id: int | None = None, files: list[LinkContent] | None = None,
    ) -> Generator[MoodAnalysis | ReadingLinks | str | ExchangeResult, None, None]:
        """Like send_message, but yields as it goes:

            1. the MoodAnalysis of the message (as soon as the models are done)
            2. ReadingLinks, if the message has links (they're read before the reply starts)
            3. pieces of reply text (str), as the LLM writes them
            4. the ExchangeResult, once the exchange is saved

        Nothing is saved if the LLM fails part-way, so a retry is safe.
        """
        yield from self._stream(self._prepare(session_id, message, user_id, files=files))

    def stream_redo(
        self, session_id: str, reply_id: int, user_id: int | None = None, new_message: str | None = None,
    ) -> Generator[MoodAnalysis | ReadingLinks | str | ExchangeResult, None, None]:
        """Redo the latest exchange, streamed like stream_message.

        reply_id is the reply being replaced; it must still be the chat's last message
        (otherwise ConflictError, e.g. another tab added a message meanwhile).
        new_message None regenerates the reply to the same message; a text edits it.
        """
        yield from self._stream(self._prepare(session_id, new_message, user_id, redo_of=reply_id))

    def _stream(self, turn: PreparedTurn) -> Generator[MoodAnalysis | ReadingLinks | str | ExchangeResult, None, None]:
        yield turn.mood
        if self._links is not None and (urls := find_links(turn.message, self._links.max_links)):
            yield ReadingLinks(len(urls))
        self._read_links(turn)
        try:
            # `yield from` passes every text piece on to our caller, and gives us
            # the generator's return value (the complete reply) at the end.
            reply = yield from self._stream_reply(turn)
        except (LLMServiceError, LLMNotConfiguredError) as exc:
            self._log_failure(exc, turn)
            raise
        yield self._save(turn, reply)

    def _stream_reply(self, turn: PreparedTurn) -> Generator[str, None, LLMReply]:
        """Stream the reply. If the AI service says the request is too big (413, before any
        text was sent), halve the attached content and try once more."""
        first_try = True
        while True:
            stream = self._llm.stream_reply(turn.message, turn.mood, turn.history, turn.support, turn.link_dicts)
            try:
                first = next(stream)          # a too-big request fails here, before any text
            except StopIteration as done:
                return done.value             # an empty reply
            except LLMServiceError as exc:
                if not (first_try and exc.status_code == 413 and self._shrink(turn)):
                    raise
                first_try = False
                continue
            yield first
            return (yield from stream)

    def _shrink(self, turn: PreparedTurn) -> bool:
        """Halve the linked/attached content and drop most memory. False if there's nothing to cut."""
        resent = [t for t in turn.history if t.links]
        if not turn.links and not resent:
            return False
        turn.links = [fit(c, len(c.text) // 2) for c in turn.links]
        for t in resent:
            t.links = [fit(LinkContent.from_dict(d), len(d.get("text") or "") // 2).to_dict() for d in t.links]
        turn.history = turn.history[-2:]
        logger.info("Request too large for the LLM plan: retrying with half the linked content")
        return True

    def _prepare(
        self, session_id: str, message: str | None, user_id: int | None, redo_of: int | None = None,
        files: list[LinkContent] | None = None,
    ) -> PreparedTurn:
        session = self._repo.get_session(session_id, user_id)
        if session is None:
            raise SessionNotFoundError(session_id)

        replaces: list[Message] = []
        before_id = None       # when redoing: only messages before the old exchange count
        if redo_of is not None:
            last = self._repo.recent_messages(session_id, 2)
            if [m.role for m in last] != ["user", "assistant"] or last[1].id != redo_of:
                raise ConflictError(
                    "Only the latest reply can be regenerated or edited. Reload the chat to see its newest messages."
                )
            replaces, before_id = last, last[0].id
            if message is None:
                message = last[0].content     # regenerate: same question, new answer
            # Files attached to the message being redone stay attached (they aren't in its text).
            files = [LinkContent.from_dict(d) for d in last[0].context or [] if d.get("source") == "file"]

        sent_at = utcnow()
        # Memory is loaded BEFORE saving the new message, so it holds only earlier turns.
        history = self._memory.get_history(session_id, before_id)

        # Links say nothing about how the user feels, so the models only see the words.
        mood = self._sentiment.analyze(strip_links(message) or message)
        # Look at how the user has felt over the last few messages (moods are saved with
        # each message): a check-in after a low streak, or crisis support.
        earlier = self._repo.recent_messages(session_id, self._check_in_cooldown * 2 + self._check_in_streak, before_id)
        support = decide_support(message, mood, earlier, self._check_in_streak, self._check_in_cooldown)
        return PreparedTurn(session, message, sent_at, history, mood, support, replaces, files=files or [])

    def _read_links(self, turn: PreparedTurn) -> None:
        """Read the message's links, add its files, and keep the prompt small enough."""
        urls = find_links(turn.message, self._links.max_links) if self._links is not None else []
        if urls or turn.files:
            # Files and links share one text budget (the LLM plan's tokens-per-minute limit).
            budget = self._content_max_chars // (len(urls) + len(turn.files))
            turn.links = [fit(f, budget) for f in turn.files] + [self._links.read(url, budget, self._vision) for url in urls]
        # Linked content is long: send less chat history with it (the LLM plan's
        # tokens-per-minute limit is shared by the content, the memory and the reply).
        if turn.links or any(t.links for t in turn.history):
            window = self._link_memory_window
            # Earlier AI replies are kept short: their gist is enough as memory, and a long
            # explanation of a video could otherwise use up the token budget by itself.
            turn.history = [
                ChatTurn(t.role, shorten(t.content, LINK_MEMORY_REPLY_CHARS)[0], t.links) if t.role == "assistant" else t
                for t in (turn.history[-window:] if window else [])
            ]

    def _log_failure(self, exc: Exception, turn: PreparedTurn) -> None:
        if self._monitoring is not None:
            self._monitoring.add_call(error_call(exc, "chat", session_id=turn.session.id, emotion=turn.mood.emotion))

    def _save(self, turn: PreparedTurn, reply: LLMReply) -> ExchangeResult:
        session, message, mood, support = turn.session, turn.message, turn.mood, turn.support
        session_id = session.id
        # Only saved after the LLM succeeds: a failed attempt leaves no
        # half-finished exchange, and the user can simply retry.
        user_msg = Message(role="user", content=message, created_at=turn.sent_at, context=turn.link_dicts, **asdict(mood))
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
        checks = run_checks(reply.content, reply.finish_reason, question=message)
        assistant_msg.evaluation = Evaluation(checks=checks, auto_score=auto_score(checks))
        call = LLMCall(
            kind="chat", status="ok", session_id=session_id, message=assistant_msg, emotion=mood.emotion,
            model=reply.model, latency_ms=reply.latency_ms, prompt_tokens=reply.prompt_tokens,
            completion_tokens=reply.completion_tokens, total_tokens=reply.total_tokens,
            finish_reason=reply.finish_reason,
        )
        # The first message names the chat. Editing it renames the chat too, unless the
        # user gave the chat their own title.
        auto_title = DEFAULT_TITLE if not turn.replaces else make_title(turn.replaces[0].content)
        if not turn.history and session.title in (DEFAULT_TITLE, auto_title):
            session.title = make_title(message)
        try:
            self._repo.add_exchange(session, user_msg, assistant_msg, extras=[call], replaces=turn.replaces)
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
