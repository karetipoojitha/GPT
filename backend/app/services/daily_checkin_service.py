"""Daily mood check-in: once a day, at a time the user picks, MoodGPT asks how they are.

There is no background job: the backend only runs while MoodGPT is started, and the
browser is the only place to show anything. Instead, the app asks "is a check-in due?"
when it opens (and every few minutes while it's open). If the user's chosen time has
passed today and today's check-in doesn't exist yet, a new chat is created that starts
with a greeting. The user's answer is analysed like any message, so the mood dashboard
gets a data point every day.

"Today" means the user's own day: the browser sends its time-zone offset with each
request, so the date and time are worked out in the user's local time.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, update
from sqlalchemy.orm import Session

from app.db.database import utcnow
from app.models.chat import DAILY_CHECKIN, ChatSession, Message
from app.models.user import User

# A few greetings so it doesn't feel robotic; the day picks one.
GREETINGS = [
    "Hi {name}! 💙 How was your day today? Tell me anything: good, bad or somewhere in between.",
    "Hey {name}, it's check-in time. 💙 How are you feeling right now, and what made today the way it was?",
    "Hi {name}! 💙 Before the day ends: what was the best part of today, and was anything hard?",
    "Hello {name}. 💙 How did today go for you? I'm here to listen, whatever kind of day it was.",
]


def local_now(tz_offset_minutes: int, now: datetime | None = None) -> datetime:
    """The user's local time. tz_offset is JavaScript's getTimezoneOffset(): UTC minus
    local time in minutes, so India (UTC+5:30) sends -330."""
    now = now or datetime.now(timezone.utc)
    return (now - timedelta(minutes=tz_offset_minutes)).replace(tzinfo=None)


def is_due(checkin_time: str | None, last_checkin_date: str | None, local: datetime) -> bool:
    """Due when check-ins are on, the chosen time has passed today, and today's isn't made yet.

    "HH:MM" strings compare correctly as text ("09:30" < "21:00"), so no parsing is needed.
    """
    if not checkin_time:
        return False
    return local.strftime("%H:%M") >= checkin_time and last_checkin_date != local.date().isoformat()


class DailyCheckinService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def set_time(self, user: User, checkin_time: str | None) -> User:
        user.checkin_time = checkin_time
        self.db.commit()
        return user

    def create_if_due(self, user: User, tz_offset_minutes: int, now: datetime | None = None) -> ChatSession | None:
        """Today's check-in chat if it was just created, otherwise None."""
        local = local_now(tz_offset_minutes, now)
        if not is_due(user.checkin_time, user.last_checkin_date, local):
            return None

        today = local.date().isoformat()
        # Claim today in one UPDATE that only succeeds if nobody claimed it yet. Two tabs
        # asking at the same moment would otherwise both create a check-in.
        claimed = self.db.execute(
            update(User)
            .where(User.id == user.id)
            .where(or_(User.last_checkin_date.is_(None), User.last_checkin_date != today))
            .values(last_checkin_date=today)
        ).rowcount
        if claimed != 1:
            self.db.rollback()
            return None

        greeting = GREETINGS[local.toordinal() % len(GREETINGS)].format(name=user.username)
        session = ChatSession(title=f"Daily check-in · {local.day} {local:%b}", user_id=user.id)
        session.messages.append(Message(role="assistant", content=greeting, support_type=DAILY_CHECKIN))
        session.updated_at = utcnow()
        self.db.add(session)
        self.db.commit()
        return session
