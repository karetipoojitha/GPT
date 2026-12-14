"""LLM monitoring: turn the call log, feedback and evaluations into page numbers.

What is measured, and why it matters for an LLM app:
  - latency      how long users wait. The average hides slow outliers, so we also
                 report p95: 95% of replies were faster than this.
  - tokens       what each reply costs (paid plans charge per token; free plans cap them)
  - errors       failed calls by type (rate limit, timeout, bad key...)
  - feedback     what users think: 👍 / 👎 and comments
  - quality      automatic rule checks on every reply, plus optional AI-judge scores
  - by emotion   does MoodGPT serve frustrated users as well as happy ones?
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from statistics import mean

from app.db.database import utcnow
from app.db.monitoring import MonitoringRepository
from app.schemas.monitoring import (
    CallStats,
    CheckStat,
    Comment,
    DayStats,
    EmotionStats,
    ErrorType,
    FeedbackStats,
    MonitoringSummary,
    QualityStats,
    RecentReply,
    SupportStats,
)
from app.services.monitoring.quality_checks import CHECKS
from app.services.mood.sentiment_service import MOOD_EMOTIONS

RECENT_REPLIES = 20
RECENT_COMMENTS = 10
PREVIEW_CHARS = 90
# Markdown symbols (#, *, _, `, >, |) are removed so previews read as plain text.
_MARKDOWN = re.compile(r"[#*_`>|]+")


def percentile(values: list[int], p: float) -> int | None:
    """Nearest-rank percentile: the value that p% of the values are at or below."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(p / 100 * len(ordered)))
    return ordered[rank - 1]


def avg(values) -> float | None:
    values = [v for v in values if v is not None]
    return round(mean(values), 2) if values else None


def avg_int(values) -> int | None:
    value = avg(values)
    return round(value) if value is not None else None


def share(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


class MonitoringService:
    def __init__(self, repo: MonitoringRepository) -> None:
        self.repo = repo

    def summary(self, days: int | None = 7, tz_offset_minutes: int = 0, now: datetime | None = None) -> MonitoringSummary:
        offset = timedelta(minutes=tz_offset_minutes)

        def local_day(moment: datetime) -> date:
            return (moment - offset).date()

        today = local_day(now or utcnow())
        if days is None:
            since = None
        else:
            start = today - timedelta(days=days - 1)
            since = datetime.combine(start, time.min, tzinfo=timezone.utc) + offset

        calls = self.repo.calls(since)
        replies = self.repo.replies(since)
        if days is None:
            firsts = [x.created_at for x in (calls[:1] + replies[:1])]
            start = local_day(min(firsts)) if firsts else None

        chat_calls = [c for c in calls if c.kind == "chat"]
        emotion_of = {c.message_id: c.emotion for c in chat_calls if c.message_id is not None}

        return MonitoringSummary(
            days=days,
            start=start,
            end=today,
            calls=self._call_stats(calls, chat_calls),
            feedback=self._feedback_stats(replies),
            quality=self._quality_stats(replies),
            support=SupportStats(
                check_ins=sum(1 for r in replies if r.support_type == "check_in"),
                crisis=sum(1 for r in replies if r.support_type == "crisis"),
            ),
            errors_by_type=self._errors(chat_calls + [c for c in calls if c.kind in ("judge", "vision", "speech", "insight", "followup")]),
            daily=self._daily(chat_calls, start, today, local_day),
            by_emotion=self._by_emotion(replies, emotion_of),
            recent=self._recent(replies, emotion_of),
        )

    # ---------- sections ----------
    @staticmethod
    def _call_stats(calls, chat_calls) -> CallStats:
        ok = [c for c in chat_calls if c.status == "ok"]
        latencies = [c.latency_ms for c in ok if c.latency_ms is not None]
        judge = [c for c in calls if c.kind == "judge"]
        return CallStats(
            total=len(chat_calls),
            ok=len(ok),
            errors=len(chat_calls) - len(ok),
            error_rate=share(len(chat_calls) - len(ok), len(chat_calls)),
            avg_latency_ms=avg_int(latencies),
            p50_latency_ms=percentile(latencies, 50),
            p95_latency_ms=percentile(latencies, 95),
            total_tokens=sum(c.total_tokens or 0 for c in ok),
            prompt_tokens=sum(c.prompt_tokens or 0 for c in ok),
            completion_tokens=sum(c.completion_tokens or 0 for c in ok),
            avg_tokens_per_reply=avg_int(c.total_tokens for c in ok),
            judge_calls=len(judge),
            judge_tokens=sum(c.total_tokens or 0 for c in judge),
            vision_calls=len(vision := [c for c in calls if c.kind == "vision"]),
            vision_tokens=sum(c.total_tokens or 0 for c in vision if c.status == "ok"),
            speech_calls=sum(1 for c in calls if c.kind == "speech"),
            insight_calls=len(insight := [c for c in calls if c.kind == "insight"]),
            insight_tokens=sum(c.total_tokens or 0 for c in insight if c.status == "ok"),
        )

    @staticmethod
    def _feedback_stats(replies) -> FeedbackStats:
        rated = [r for r in replies if r.feedback is not None]
        up = sum(1 for r in rated if r.feedback.rating > 0)
        comments = sorted(
            (r for r in rated if r.feedback.comment), key=lambda r: r.feedback.updated_at, reverse=True
        )[:RECENT_COMMENTS]
        return FeedbackStats(
            up=up,
            down=len(rated) - up,
            satisfaction=share(up, len(rated)),
            rated_share=share(len(rated), len(replies)),
            recent_comments=[
                Comment(message_id=r.id, session_id=r.session_id, rating=r.feedback.rating,
                        comment=r.feedback.comment, at=r.feedback.updated_at)
                for r in comments
            ],
        )

    def _quality_stats(self, replies) -> QualityStats:
        evaluations = [r.evaluation for r in replies if r.evaluation is not None]
        judged = [e for e in evaluations if e.helpfulness is not None]   # tried-but-unreadable don't count
        checks = []
        for key, label in CHECKS.items():
            results = [e.checks.get(key) for e in evaluations if key in (e.checks or {})]
            failed = sum(1 for passed in results if not passed)
            checks.append(CheckStat(key=key, label=label, failed=failed, pass_rate=share(len(results) - failed, len(results))))
        return QualityStats(
            replies=len(replies),
            avg_auto_score=avg(e.auto_score for e in evaluations),
            checks=checks,
            judged=len(judged),
            pending_judge=self.repo.count_unjudged(),
            avg_helpfulness=avg(e.helpfulness for e in judged),
            avg_tone_match=avg(e.tone_match for e in judged),
        )

    @staticmethod
    def _errors(calls) -> list[ErrorType]:
        groups: dict[str, list] = defaultdict(list)
        for c in calls:
            if c.status == "error":
                label = c.error_type or "Unknown"
                suffix = {"judge": " (AI evaluation)", "vision": " (reading pictures)", "speech": " (voice)", "insight": " (weekly reflection)", "followup": " (follow-up)"}.get(c.kind, "")
                groups[f"{label}{suffix}"].append(c.created_at)
        result = [ErrorType(error_type=k, count=len(v), last_at=max(v)) for k, v in groups.items()]
        return sorted(result, key=lambda e: e.count, reverse=True)

    @staticmethod
    def _daily(chat_calls, start: date | None, end: date, local_day) -> list[DayStats]:
        if start is None:
            return []
        per_day: dict[date, list] = defaultdict(list)
        for c in chat_calls:
            per_day[local_day(c.created_at)].append(c)
        result, day = [], start
        while day <= end:
            items = per_day.get(day, [])
            latencies = [c.latency_ms for c in items if c.status == "ok" and c.latency_ms is not None]
            result.append(
                DayStats(
                    date=day,
                    calls=len(items),
                    errors=sum(1 for c in items if c.status == "error"),
                    avg_latency_ms=avg_int(latencies),
                    p95_latency_ms=percentile(latencies, 95),
                    tokens=sum(c.total_tokens or 0 for c in items),
                )
            )
            day += timedelta(days=1)
        return result

    @staticmethod
    def _by_emotion(replies, emotion_of) -> list[EmotionStats]:
        groups: dict[str, list] = defaultdict(list)
        for r in replies:
            groups[emotion_of.get(r.id) or "Unknown"].append(r)
        result = []
        for emotion in [*MOOD_EMOTIONS, "Unknown"]:
            items = groups.get(emotion)
            if not items:
                continue
            ratings = Counter(r.feedback.rating for r in items if r.feedback)
            judged = [r.evaluation for r in items if r.evaluation and r.evaluation.judged_at]
            result.append(
                EmotionStats(
                    emotion=emotion,
                    replies=len(items),
                    avg_latency_ms=avg_int(r.latency_ms for r in items),
                    up=ratings[1],
                    down=ratings[-1],
                    satisfaction=share(ratings[1], ratings[1] + ratings[-1]),
                    avg_helpfulness=avg(e.helpfulness for e in judged),
                    avg_tone_match=avg(e.tone_match for e in judged),
                )
            )
        return result

    @staticmethod
    def _recent(replies, emotion_of) -> list[RecentReply]:
        result = []
        for r in reversed(replies[-RECENT_REPLIES:]):
            e = r.evaluation
            text = " ".join(_MARKDOWN.sub(" ", r.content).split())
            result.append(
                RecentReply(
                    message_id=r.id,
                    session_id=r.session_id,
                    created_at=r.created_at,
                    emotion=emotion_of.get(r.id),
                    preview=text[:PREVIEW_CHARS] + ("…" if len(text) > PREVIEW_CHARS else ""),
                    latency_ms=r.latency_ms,
                    total_tokens=r.total_tokens,
                    rating=r.rating,
                    auto_score=e.auto_score if e else None,
                    failed_checks=[k for k, passed in (e.checks or {}).items() if not passed] if e else [],
                    helpfulness=e.helpfulness if e else None,
                    tone_match=e.tone_match if e else None,
                    judge_reason=e.judge_reason if e else None,
                )
            )
        return result
