"""Weekly mood reflection.

    GET  /api/insights/week?tz_offset=-330   the latest reflection, and whether a new one can be written
    POST /api/insights/week?tz_offset=-330   write today's reflection (one LLM call)

GET never calls the LLM; the dashboard POSTs when there's no reflection for today yet,
so a reflection is written at most about once a day unless the user asks again.
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_chat_repository, get_current_user, get_db, get_llm_service, get_monitoring_repository
from app.db.monitoring_repository import MonitoringRepository
from app.db.repositories import ChatRepository
from app.models.user import User
from app.schemas.insight import ReflectionOut, WeekOut
from app.services.insight_service import MIN_MESSAGES, InsightError, InsightService, WeekState
from app.services.llm_service import LLMService

router = APIRouter(prefix="/insights", tags=["insights"])
TZ = Query(0, ge=-840, le=840, description="Minutes: UTC minus local time (Date.getTimezoneOffset())")


def get_insight_service(
    db: Session = Depends(get_db),
    repo: ChatRepository = Depends(get_chat_repository),
    llm: LLMService = Depends(get_llm_service),
    monitoring: MonitoringRepository = Depends(get_monitoring_repository),
) -> InsightService:
    return InsightService(db, repo, llm, log_call=monitoring.add_call)


def _out(state: WeekState) -> WeekOut:
    return WeekOut(
        reflection=ReflectionOut.model_validate(state.insight) if state.insight else None,
        is_today=state.is_today, messages=state.messages, new_messages=state.new_messages,
        can_write=state.can_write, min_messages=MIN_MESSAGES,
    )


@router.get("/week", response_model=WeekOut)
def get_week(tz_offset: int = TZ, user: User = Depends(get_current_user),
             service: InsightService = Depends(get_insight_service)) -> WeekOut:
    return _out(service.state(user.id, tz_offset))


@router.post("/week", response_model=WeekOut)
def write_week(tz_offset: int = TZ, user: User = Depends(get_current_user),
               service: InsightService = Depends(get_insight_service)) -> WeekOut:
    try:
        return _out(service.write(user.id, tz_offset))
    except InsightError as exc:
        raise HTTPException(exc.status_code, detail=exc.user_message) from exc
