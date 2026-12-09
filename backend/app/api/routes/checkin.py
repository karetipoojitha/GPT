"""Daily mood check-in API (see app/services/daily_checkin_service.py).

    GET  /api/checkin/settings                  your check-in time (null = off)
    PUT  /api/checkin/settings                  {"time": "21:00"} or {"time": null}
    POST /api/checkin/today?tz_offset=-330      create today's check-in chat if it's due
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db
from app.models.user import User
from app.schemas.checkin import CheckinSettings, CheckinToday
from app.schemas.session import SessionOut
from app.services.daily_checkin_service import DailyCheckinService

router = APIRouter(prefix="/checkin", tags=["daily check-in"])


@router.get("/settings", response_model=CheckinSettings)
def read_settings(user: User = Depends(get_current_user)):
    return CheckinSettings(time=user.checkin_time)


@router.put("/settings", response_model=CheckinSettings)
def save_settings(body: CheckinSettings, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    DailyCheckinService(db).set_time(user, body.time)
    return CheckinSettings(time=user.checkin_time)


# POST, not GET: it can create a chat.
@router.post("/today", response_model=CheckinToday)
def checkin_today(
    # The browser's getTimezoneOffset(): minutes from local time to UTC (India: -330).
    tz_offset: int = Query(0, ge=-840, le=840),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = DailyCheckinService(db).create_if_due(user, tz_offset)
    if session is None:
        return CheckinToday()
    return CheckinToday(session=SessionOut.model_validate(session).model_copy(update={"message_count": 1}))
