"""Daily mood check-in API (see app/services/wellbeing/daily_checkin_service.py).

    GET  /api/checkin/settings                  your check-in time (null = off) and follow-ups on/off
    PUT  /api/checkin/settings                  {"time": "21:00", "follow_ups": true}; a left-out field is unchanged
    POST /api/checkin/today?tz_offset=-330      create today's check-in or follow-up chat if it's due
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db, get_llm_service, get_monitoring_repository
from app.db.monitoring import MonitoringRepository
from app.models.user import User
from app.schemas.checkin import CheckinSettings, CheckinToday
from app.schemas.session import SessionOut
from app.services.wellbeing.daily_checkin_service import DailyCheckinService
from app.services.chat.llm_service import LLMService

router = APIRouter(prefix="/checkin", tags=["daily check-in"])


@router.get("/settings", response_model=CheckinSettings)
def read_settings(user: User = Depends(get_current_user)):
    return CheckinSettings(time=user.checkin_time, follow_ups=user.followups_enabled)


@router.put("/settings", response_model=CheckinSettings)
def save_settings(body: CheckinSettings, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    service = DailyCheckinService(db)
    if "time" in body.model_fields_set:
        service.set_time(user, body.time)
    if body.follow_ups is not None:
        service.set_follow_ups(user, body.follow_ups)
    return CheckinSettings(time=user.checkin_time, follow_ups=user.followups_enabled)


# POST, not GET: it can create a chat.
@router.post("/today", response_model=CheckinToday)
def checkin_today(
    # The browser's getTimezoneOffset(): minutes from local time to UTC (India: -330).
    tz_offset: int = Query(0, ge=-840, le=840),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    llm: LLMService = Depends(get_llm_service),
    monitoring: MonitoringRepository = Depends(get_monitoring_repository),
):
    # A follow-up after a hard day is written by the AI (one call, at most once a day).
    session = DailyCheckinService(db, llm, log_call=monitoring.add_call).create_if_due(user, tz_offset)
    if session is None:
        return CheckinToday()
    return CheckinToday(session=SessionOut.model_validate(session).model_copy(update={"message_count": 1}))
