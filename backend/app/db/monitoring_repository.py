"""Repository for monitoring data: the LLM call log, feedback and evaluations."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import or_, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.db.database import utcnow
from app.models.chat import PROACTIVE, Message
from app.models.monitoring import Evaluation, Feedback, LLMCall


class MonitoringRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def save(self) -> None:
        self.db.commit()

    # ---------- call log ----------
    def add_call(self, call: LLMCall) -> LLMCall:
        self.db.add(call)
        self.db.commit()
        return call

    def calls(self, since: datetime | None = None) -> list[LLMCall]:
        stmt = select(LLMCall).order_by(LLMCall.created_at)
        if since is not None:
            stmt = stmt.where(LLMCall.created_at >= since)
        return list(self.db.scalars(stmt))

    # ---------- replies with their feedback + evaluation ----------
    def get_message(self, message_id: int) -> Message | None:
        return self.db.get(Message, message_id)

    def replies(self, since: datetime | None = None) -> list[Message]:
        """Assistant replies, oldest first, with feedback and evaluation loaded in 2 extra queries
        (selectinload) instead of 2 per reply. Daily check-in greetings are fixed texts, not
        AI replies, so they're left out, and so are follow-ups (openers with no question to answer)."""
        stmt = (
            select(Message)
            .where(Message.role == "assistant", or_(Message.support_type.is_(None), Message.support_type.not_in(PROACTIVE)))
            .options(selectinload(Message.feedback), selectinload(Message.evaluation))
            .order_by(Message.id)
        )
        if since is not None:
            stmt = stmt.where(Message.created_at >= since)
        return list(self.db.scalars(stmt))

    def question_for(self, answer: Message) -> Message | None:
        """The user message that a reply answered: the one just before it in the same chat."""
        stmt = (
            select(Message)
            .where(Message.session_id == answer.session_id, Message.id < answer.id, Message.role == "user")
            .order_by(Message.id.desc())
            .limit(1)
        )
        return self.db.scalars(stmt).first()

    def questions_for(self, answers: list[Message]) -> dict[int, Message]:
        """{reply id: the user message it answered}, for many replies at once."""
        if not answers:
            return {}
        session_ids = {a.session_id for a in answers}
        stmt = (
            select(Message)
            .where(Message.session_id.in_(session_ids), Message.role == "user")
            .order_by(Message.id)
        )
        by_session: dict[str, list[Message]] = {}
        for m in self.db.scalars(stmt):
            by_session.setdefault(m.session_id, []).append(m)
        result = {}
        for a in answers:
            earlier = [m for m in by_session.get(a.session_id, []) if m.id < a.id]
            if earlier:
                result[a.id] = earlier[-1]
        return result

    # ---------- feedback ----------
    def set_feedback(self, message: Message, rating: int, comment: str | None) -> Feedback:
        if message.feedback is None:
            try:
                message.feedback = Feedback(rating=rating, comment=comment)
                self.db.commit()
                return message.feedback
            except IntegrityError:
                # Two clicks raced: another request saved this reply's first rating
                # a moment ago (feedback.message_id is UNIQUE). Update that row instead.
                self.db.rollback()
                self.db.refresh(message)
        message.feedback.rating = rating
        message.feedback.comment = comment
        message.feedback.updated_at = utcnow()
        self.db.commit()
        return message.feedback

    def delete_feedback(self, message: Message) -> None:
        message.feedback = None          # delete-orphan cascade removes the row
        self.db.commit()

    # ---------- evaluations ----------
    def unjudged(self, limit: int) -> list[tuple[Evaluation, Message, Message | None]]:
        """Newest replies not yet judged, as (evaluation, reply, user question or None)."""
        stmt = (
            select(Evaluation)
            .join(Message, Message.id == Evaluation.message_id)
            .where(Evaluation.judged_at.is_(None))
            .order_by(Message.id.desc())
            .limit(limit)
        )
        return [(e, e.message, self.question_for(e.message)) for e in self.db.scalars(stmt)]

    def count_unjudged(self) -> int:
        return self.db.scalar(select(func.count(Evaluation.id)).where(Evaluation.judged_at.is_(None))) or 0
