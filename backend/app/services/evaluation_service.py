"""AI evaluation ("LLM-as-a-judge"): the model grades MoodGPT's own replies.

For each reply we show the judge the user's message, the mood that was detected
and the reply, and ask for two 1-5 scores as JSON:

    helpfulness  did it answer the question accurately and clearly?
    tone_match   did the tone suit how the user felt?

Why on demand? Every evaluation is one more LLM call. On a free plan with rate
limits, scoring every reply automatically would use up the quota, so the
monitoring page scores a small batch when you click "Run AI evaluation".

A judge is itself an LLM and can be wrong, so treat its scores as a trend
across many replies, not as the truth about any single one.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass

from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel, Field, ValidationError

from app.core.exceptions import LLMNotConfiguredError, LLMServiceError
from app.db.database import utcnow
from app.db.monitoring_repository import MonitoringRepository
from app.models.monitoring import LLMCall
from app.services.llm_service import LLMService

logger = logging.getLogger(__name__)

JUDGE_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You are a strict, fair evaluator of an emotionally intelligent AI assistant called MoodGPT.\n"
            "MoodGPT must answer accurately, explain in plain words (giving code only when the user "
            "asks for code), and adapt its tone "
            "to the user's mood without mentioning that the mood was analysed.\n\n"
            "Score the assistant's reply on two 1-5 scales:\n"
            "- helpfulness: 1 = wrong or useless, 3 = partly answers, 5 = accurate, complete and clear\n"
            "- tone_match: 1 = tone clashes with the user's mood, 3 = neutral, 5 = tone fits the mood very well\n\n"
            'Respond with ONLY a JSON object: {{"helpfulness": <1-5>, "tone_match": <1-5>, '
            '"reason": "<one short sentence>"}}',
        ),
        (
            "human",
            "User's mood: {emotion} (sentiment: {sentiment})\n\n"
            "User's message:\n<<<\n{question}\n>>>\n\n"
            "Assistant's reply:\n<<<\n{answer}\n>>>",
        ),
    ]
)

# Long texts are shortened before judging, to limit tokens.
MAX_CHARS = 3000


class JudgeVerdict(BaseModel):
    helpfulness: int = Field(ge=1, le=5)
    tone_match: int = Field(ge=1, le=5)
    reason: str = Field(default="", max_length=500)


def parse_verdict(text: str) -> JudgeVerdict:
    """Read the judge's JSON, even if it wrapped it in extra words or a code fence."""
    match = re.search(r"\{.*\}", text or "", re.DOTALL)
    if not match:
        raise ValueError("no JSON object in judge reply")
    data = json.loads(match.group(0))
    if isinstance(data.get("reason"), str):
        data["reason"] = data["reason"][:500]
    return JudgeVerdict.model_validate(data)


@dataclass
class EvaluationRun:
    evaluated: int
    failed: int
    remaining: int
    error: str | None = None


class EvaluationService:
    def __init__(self, repo: MonitoringRepository, llm: LLMService) -> None:
        self.repo = repo
        self.llm = llm

    def evaluate_pending(self, limit: int) -> EvaluationRun:
        """Judge up to `limit` of the newest replies that have no AI score yet."""
        evaluated = failed = 0
        error = None
        for evaluation, answer, question in self.repo.unjudged(limit):
            if question is None:
                self._give_up(evaluation, "No user message to compare this reply with.")
                failed += 1
                continue
            inputs = {
                "emotion": question.emotion or "Neutral",
                "sentiment": question.sentiment or "Neutral",
                "question": question.content[:MAX_CHARS],
                "answer": answer.content[:MAX_CHARS],
            }
            try:
                reply = self.llm.complete(JUDGE_PROMPT, inputs)
            except (LLMServiceError, LLMNotConfiguredError) as exc:
                # The service itself is failing (rate limit, bad key...): log it and stop the batch.
                self.repo.add_call(error_call(exc, kind="judge", session_id=answer.session_id))
                error = getattr(exc, "user_message", "The LLM is not configured.")
                failed += 1
                break

            self.repo.add_call(
                LLMCall(
                    kind="judge", status="ok", session_id=answer.session_id, model=reply.model,
                    latency_ms=reply.latency_ms, prompt_tokens=reply.prompt_tokens,
                    completion_tokens=reply.completion_tokens, total_tokens=reply.total_tokens,
                    finish_reason=reply.finish_reason,
                )
            )
            try:
                verdict = parse_verdict(reply.content)
            except (ValueError, ValidationError):
                # Mark it as tried, so the next click moves on instead of paying for it again.
                logger.warning("Judge reply for message %s was not valid JSON scores", answer.id)
                self._give_up(evaluation, "The evaluator's answer couldn't be read, so this reply has no score.", reply.model)
                failed += 1
                continue

            evaluation.helpfulness = verdict.helpfulness
            evaluation.tone_match = verdict.tone_match
            evaluation.judge_reason = verdict.reason
            evaluation.judge_model = reply.model
            evaluation.judged_at = utcnow()
            self.repo.save()
            evaluated += 1

        return EvaluationRun(evaluated=evaluated, failed=failed, remaining=self.repo.count_unjudged(), error=error)

    def _give_up(self, evaluation, reason: str, model: str | None = None) -> None:
        """Record an attempt that produced no scores (scores stay empty)."""
        evaluation.judge_reason = reason
        evaluation.judge_model = model
        evaluation.judged_at = utcnow()
        self.repo.save()


def error_call(exc: Exception, kind: str, session_id: str | None = None, emotion: str | None = None) -> LLMCall:
    """A call-log row for a failed LLM request."""
    if isinstance(exc, LLMNotConfiguredError):
        error_type, status = "NotConfigured", 503
    else:
        error_type, status = exc.error_type or type(exc).__name__, exc.status_code
    return LLMCall(
        kind=kind, status="error", session_id=session_id, emotion=emotion,
        error_type=error_type, http_status=status,
    )

