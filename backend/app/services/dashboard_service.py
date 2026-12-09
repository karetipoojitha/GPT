"""Mood analytics: turn the stored message moods into dashboard numbers.

The repository loads the raw rows (one per user message); this service does the
counting in plain Python with collections.Counter, which is easy to read and
fast enough for a personal chat history.

Key ideas:
  - mood score   = (positive - negative) / total, from -1 (all negative) to +1 (all positive)
  - local days   = messages are stored in UTC, but "today" means the user's day, so the
                   browser sends its time-zone offset and days are counted in local time
  - comparison   = for a 7/30/90-day view, the same-length period just before it is also
                   scored, so the dashboard can say whether mood went up or down
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone

from app.core.exceptions import SessionNotFoundError
from app.db.database import utcnow
from app.db.repositories import ChatRepository
from app.schemas.dashboard import DashboardSummary, DayMood, SessionMood
from app.services.sentiment_service import MOOD_EMOTIONS

SENTIMENTS = ["Positive", "Neutral", "Negative"]
MAX_SESSIONS = 20


def mood_score(sentiments: Counter) -> float | None:
    total = sum(sentiments.values())
    if total == 0:
        return None
    return round((sentiments["Positive"] - sentiments["Negative"]) / total, 3)


def top_emotion(emotions: Counter) -> str | None:
    """Most frequent emotion; ties go to the one listed first in MOOD_EMOTIONS."""
    if not emotions:
        return None
    return max(MOOD_EMOTIONS, key=lambda e: (emotions[e], -MOOD_EMOTIONS.index(e)))


class DashboardService:
    def __init__(self, repo: ChatRepository) -> None:
        self.repo = repo

    def summary(
        self,
        days: int | None = 30,
        session_id: str | None = None,
        tz_offset_minutes: int = 0,
        now: datetime | None = None,
        user_id: int | None = None,
    ) -> DashboardSummary:
        """Build the dashboard for the last `days` days (None = all time).

        tz_offset_minutes follows JavaScript's Date.getTimezoneOffset():
        UTC minus local time, so India (UTC+5:30) sends -330.
        With user_id, only that user's chats are counted.
        """
        if session_id is not None and self.repo.get_session(session_id, user_id) is None:
            raise SessionNotFoundError(session_id)

        offset = timedelta(minutes=tz_offset_minutes)

        def local_day(moment: datetime) -> date:
            return (moment - offset).date()

        def utc_start_of(day: date) -> datetime:
            return datetime.combine(day, time.min, tzinfo=timezone.utc) + offset

        today = local_day(now or utcnow())

        # Load this period, plus the previous period of the same length for comparison.
        if days is None:
            rows = self.repo.mood_messages(session_id=session_id, user_id=user_id)
            previous_rows = []
            start = local_day(rows[0].created_at) if rows else None
        else:
            start = today - timedelta(days=days - 1)
            loaded = self.repo.mood_messages(
                since=utc_start_of(start - timedelta(days=days)), session_id=session_id, user_id=user_id
            )
            current_from = utc_start_of(start)
            rows = [r for r in loaded if r.created_at >= current_from]
            previous_rows = [r for r in loaded if r.created_at < current_from]

        sentiments = Counter(r.sentiment for r in rows)
        emotions = Counter(r.emotion for r in rows if r.emotion)
        total = len(rows)

        return DashboardSummary(
            days=days,
            start=start,
            end=today,
            total_messages=total,
            total_sessions=len({r.session_id for r in rows}),
            mood_score=mood_score(sentiments),
            previous_mood_score=mood_score(Counter(r.sentiment for r in previous_rows)),
            positive_share=round(sentiments["Positive"] / total, 3) if total else None,
            negative_share=round(sentiments["Negative"] / total, 3) if total else None,
            top_emotion=top_emotion(emotions),
            sentiment_counts={s: sentiments[s] for s in SENTIMENTS},
            emotion_counts={e: emotions[e] for e in MOOD_EMOTIONS},
            daily=self._daily(rows, start, today, local_day),
            sessions=self._sessions(rows),
        )

    @staticmethod
    def _daily(rows, start: date | None, end: date, local_day) -> list[DayMood]:
        """One entry per day from start to end, including days with no messages,
        so the chart's time axis has no gaps."""
        if start is None:
            return []
        per_day: dict[date, Counter] = defaultdict(Counter)
        for r in rows:
            per_day[local_day(r.created_at)][r.sentiment] += 1

        result = []
        day = start
        while day <= end:
            counts = per_day.get(day, Counter())
            result.append(
                DayMood(
                    date=day,
                    positive=counts["Positive"],
                    neutral=counts["Neutral"],
                    negative=counts["Negative"],
                    total=sum(counts.values()),
                    mood_score=mood_score(counts),
                )
            )
            day += timedelta(days=1)
        return result

    @staticmethod
    def _sessions(rows) -> list[SessionMood]:
        """Per-chat summary, most recently active first."""
        groups: dict[str, list] = defaultdict(list)
        for r in rows:
            groups[r.session_id].append(r)

        sessions = [
            SessionMood(
                id=session_id,
                title=items[-1].title,
                messages=len(items),
                top_emotion=top_emotion(Counter(r.emotion for r in items if r.emotion)) or "Neutral",
                mood_score=mood_score(Counter(r.sentiment for r in items)),
                last_message_at=items[-1].created_at,
            )
            for session_id, items in groups.items()
        ]
        sessions.sort(key=lambda s: s.last_message_at, reverse=True)
        return sessions[:MAX_SESSIONS]
