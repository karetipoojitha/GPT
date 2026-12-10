"""Repository: all SQL for chat sessions and messages lives here.

Services call these methods instead of writing queries, so the business logic
doesn't depend on how data is stored.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.exc import StaleDataError

from app.core.exceptions import SessionNotFoundError
from app.db.database import utcnow
from app.models.chat import DEFAULT_TITLE, ChatSession, Message
from app.models.monitoring import LLMCall


class ChatRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    # ---------- sessions ----------
    def create_session(self, title: str | None = None, user_id: int | None = None) -> ChatSession:
        session = ChatSession(title=title or DEFAULT_TITLE, user_id=user_id)
        self.db.add(session)
        self.db.commit()
        return session

    def get_session(self, session_id: str, user_id: int | None = None) -> ChatSession | None:
        """The chat, or None if it doesn't exist or (when user_id is given) belongs to someone else.

        Someone else's chat looks exactly like a missing one (404), so ids can't be probed.
        """
        session = self.db.get(ChatSession, session_id)
        if session is None or (user_id is not None and session.user_id != user_id):
            return None
        return session

    def list_sessions(self, user_id: int | None = None, limit: int | None = 100) -> list[tuple[ChatSession, int]]:
        """Most recently active first, with each session's message count (one user's, if given)."""
        counts = (
            select(Message.session_id, func.count(Message.id).label("n"))
            .group_by(Message.session_id)
            .subquery()
        )
        stmt = (
            select(ChatSession, func.coalesce(counts.c.n, 0))
            .outerjoin(counts, counts.c.session_id == ChatSession.id)
            .order_by(ChatSession.updated_at.desc())
            .limit(limit)
        )
        if user_id is not None:
            stmt = stmt.where(ChatSession.user_id == user_id)
        return [(row[0], row[1]) for row in self.db.execute(stmt)]

    def rename_session(self, session: ChatSession, title: str) -> ChatSession:
        session.title = title
        session.updated_at = utcnow()
        self.db.commit()
        return session

    def delete_session(self, session: ChatSession) -> None:
        # Keep the LLM call log (monitoring history), but unlink it from the deleted replies.
        reply_ids = select(Message.id).where(Message.session_id == session.id)
        self.db.execute(update(LLMCall).where(LLMCall.message_id.in_(reply_ids)).values(message_id=None))
        self.db.delete(session)
        self.db.commit()

    # ---------- messages ----------
    def list_messages(self, session_id: str) -> list[Message]:
        stmt = (
            select(Message)
            .where(Message.session_id == session_id)
            .options(selectinload(Message.feedback))   # for each reply's 👍 / 👎, in one extra query
            .order_by(Message.id)
        )
        return list(self.db.scalars(stmt))

    def recent_messages(self, session_id: str, limit: int, before_id: int | None = None) -> list[Message]:
        """The last `limit` messages, returned oldest-first (conversation order).

        With before_id, only messages older than that one (used when an exchange is redone).
        """
        stmt = (
            select(Message)
            .where(Message.session_id == session_id)
            .order_by(Message.id.desc())
            .limit(limit)
        )
        if before_id is not None:
            stmt = stmt.where(Message.id < before_id)
        return list(reversed(self.db.scalars(stmt).all()))

    def get_message(self, message_id: int, user_id: int) -> Message | None:
        """The message, or None if it doesn't exist or is in someone else's chat."""
        message = self.db.get(Message, message_id)
        if message is None or message.session.user_id != user_id:
            return None
        return message

    def set_important(self, message: Message, important: bool) -> Message:
        """Star or unstar a message. Starring again keeps the first time it was starred."""
        if important and message.important_at is None:
            message.important_at = utcnow()
        elif not important:
            message.important_at = None
        self.db.commit()
        return message

    def list_important(self, user_id: int, limit: int = 500) -> list[tuple[Message, str]]:
        """The user's starred messages, most recently starred first, with their chat's title."""
        stmt = (
            select(Message, ChatSession.title)
            .join(ChatSession, ChatSession.id == Message.session_id)
            .where(Message.important_at.is_not(None), ChatSession.user_id == user_id)
            .order_by(Message.important_at.desc(), Message.id.desc())
            .limit(limit)
        )
        return [(row[0], row[1]) for row in self.db.execute(stmt)]

    def count_messages(self, session_id: str) -> int:
        stmt = select(func.count(Message.id)).where(Message.session_id == session_id)
        return self.db.scalar(stmt) or 0

    # ---------- dashboard ----------
    def mood_messages(self, since: datetime | None = None, session_id: str | None = None, user_id: int | None = None):
        """User messages that have a detected mood, oldest first, with their chat's title.

        Each row has: created_at, sentiment, emotion, session_id, title.
        Only the columns the dashboard needs are loaded (not the message text).
        """
        stmt = (
            select(
                Message.created_at,
                Message.sentiment,
                Message.emotion,
                Message.session_id,
                ChatSession.title,
            )
            .join(ChatSession, ChatSession.id == Message.session_id)
            .where(Message.role == "user", Message.sentiment.is_not(None))
            .order_by(Message.created_at)
        )
        if since is not None:
            stmt = stmt.where(Message.created_at >= since)
        if session_id is not None:
            stmt = stmt.where(Message.session_id == session_id)
        if user_id is not None:
            stmt = stmt.where(ChatSession.user_id == user_id)
        return list(self.db.execute(stmt))

    def mood_texts(self, since: datetime, user_id: int, limit: int = 80):
        """The user's own messages since a moment, newest `limit`, returned oldest first.

        Each row has: created_at, content, sentiment, emotion. For the weekly reflection.
        """
        stmt = (
            select(Message.created_at, Message.content, Message.sentiment, Message.emotion)
            .join(ChatSession, ChatSession.id == Message.session_id)
            .where(Message.role == "user", Message.sentiment.is_not(None),
                   Message.created_at >= since, ChatSession.user_id == user_id)
            .order_by(Message.created_at.desc())
            .limit(limit)
        )
        return list(reversed(list(self.db.execute(stmt))))

    def add_exchange(
        self, session: ChatSession, user_msg: Message, assistant_msg: Message,
        extras: list | None = None, replaces: list[Message] | None = None,
    ) -> None:
        """Save a user message and its reply together: both or neither (one transaction).

        `extras` are other rows saved in the same transaction (e.g. the LLM call log entry).
        `replaces` are messages deleted in the same transaction (regenerate / edit): the
        old exchange only disappears if the new one is saved.
        """
        try:
            if replaces:
                # Keep the old reply's LLM call in the log (it used tokens), but unlink it.
                old_ids = [m.id for m in replaces]
                self.db.execute(update(LLMCall).where(LLMCall.message_id.in_(old_ids)).values(message_id=None))
                for old in replaces:
                    session.messages.remove(old)   # delete-orphan: removing it deletes the row
            session.messages.extend([user_msg, assistant_msg])
            self.db.add_all(extras or [])
            session.updated_at = utcnow()
            self.db.commit()
        except (StaleDataError, IntegrityError) as exc:
            # The chat was deleted (e.g. in another tab) while its reply was being generated.
            self.db.rollback()
            raise SessionNotFoundError(session.id) from exc
        except Exception:
            self.db.rollback()
            raise
