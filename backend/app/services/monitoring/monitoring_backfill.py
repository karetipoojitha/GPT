"""One-time backfill: give replies saved before Phase 7 a call-log row and quality checks.

Runs at startup and only touches replies that have no evaluation yet, so running
it again does nothing. Old replies have no finish_reason, so "not cut off" passes for them.
"""
from __future__ import annotations

import logging

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.db.monitoring import MonitoringRepository
from app.models.chat import PROACTIVE, Message
from app.models.monitoring import Evaluation, LLMCall
from app.services.monitoring.quality_checks import auto_score, run_checks

logger = logging.getLogger(__name__)


def backfill_monitoring(db: Session) -> int:
    stmt = (
        select(Message)
        .outerjoin(Evaluation, Evaluation.message_id == Message.id)
        .where(Message.role == "assistant", Evaluation.id.is_(None))
        .where(or_(Message.support_type.is_(None), Message.support_type.not_in(PROACTIVE)))  # MoodGPT's own openers
        .order_by(Message.id)
    )
    replies = list(db.scalars(stmt))
    if not replies:
        return 0

    questions = MonitoringRepository(db).questions_for(replies)
    for reply in replies:
        question = questions.get(reply.id)
        checks = run_checks(reply.content, question=question.content if question else None)
        reply.evaluation = Evaluation(checks=checks, auto_score=auto_score(checks), created_at=reply.created_at)
        db.add(
            LLMCall(
                kind="chat", status="ok", created_at=reply.created_at, session_id=reply.session_id,
                message_id=reply.id, emotion=question.emotion if question else None, model=reply.model,
                latency_ms=reply.latency_ms, prompt_tokens=reply.prompt_tokens,
                completion_tokens=reply.completion_tokens, total_tokens=reply.total_tokens,
            )
        )
    db.commit()
    logger.info("Monitoring backfill: added call log and quality checks for %d earlier replies", len(replies))
    return len(replies)
