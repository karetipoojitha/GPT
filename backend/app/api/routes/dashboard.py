"""Mood analytics dashboard API.

    GET /api/dashboard?days=30&session_id=...&tz_offset=-330

    days        7, 30, 90 ... up to 365; 0 = all time (default 30)
    session_id  optional: only this chat
    tz_offset   the browser's new Date().getTimezoneOffset(), so "today" is the user's day
"""
from fastapi import APIRouter, Depends, Query

from app.api.dependencies import get_chat_repository, get_current_user
from app.db.repositories import ChatRepository
from app.models.user import User
from app.schemas.dashboard import DashboardSummary
from app.services.dashboard_service import DashboardService

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("", response_model=DashboardSummary)
def get_dashboard(
    days: int = Query(30, ge=0, le=365, description="Period length in days; 0 = all time"),
    session_id: str | None = Query(None, max_length=36),
    tz_offset: int = Query(0, ge=-840, le=840, description="Minutes: UTC minus local time"),
    repo: ChatRepository = Depends(get_chat_repository),
    user: User = Depends(get_current_user),
):
    # Each user's dashboard covers only their own chats.
    return DashboardService(repo).summary(
        days=days or None, session_id=session_id, tz_offset_minutes=tz_offset, user_id=user.id
    )
