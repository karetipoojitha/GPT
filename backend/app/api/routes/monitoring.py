"""LLM monitoring & evaluation API (Phase 7).

    GET    /api/monitoring?days=7&tz_offset=-330    numbers for the monitoring page
    POST   /api/monitoring/evaluate?limit=5         AI-judge the newest unscored replies
    PUT    /api/messages/{id}/feedback              {"rating": 1 | -1, "comment": "..."}
    DELETE /api/messages/{id}/feedback              remove your 👍 / 👎

Monitoring is admin only and covers every user. Feedback: any user, on their own replies.
"""
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.api.dependencies import get_admin_user, get_current_user, get_llm_service, get_monitoring_repository
from app.core.config import get_settings
from app.core.exceptions import MessageNotFoundError
from app.db.monitoring import MonitoringRepository
from app.models.chat import Message
from app.models.user import User
from app.schemas.monitoring import EvaluationRunOut, FeedbackIn, FeedbackOut, MonitoringSummary
from app.services.monitoring.evaluation_service import EvaluationService
from app.services.chat.llm_service import LLMService
from app.services.monitoring.monitoring_service import MonitoringService

router = APIRouter(tags=["monitoring"])


@router.get("/monitoring", response_model=MonitoringSummary)
def get_monitoring(
    days: int = Query(7, ge=0, le=365, description="Period length in days; 0 = all time"),
    tz_offset: int = Query(0, ge=-840, le=840, description="Minutes: UTC minus local time"),
    repo: MonitoringRepository = Depends(get_monitoring_repository),
    _: User = Depends(get_admin_user),
):
    return MonitoringService(repo).summary(days=days or None, tz_offset_minutes=tz_offset)


# Plain `def`: each evaluation is a blocking LLM call.
@router.post("/monitoring/evaluate", response_model=EvaluationRunOut)
def run_evaluation(
    limit: int | None = Query(None, ge=1, le=20, description="Defaults to EVALUATION_BATCH_SIZE"),
    repo: MonitoringRepository = Depends(get_monitoring_repository),
    llm: LLMService = Depends(get_llm_service),
    _: User = Depends(get_admin_user),
):
    run = EvaluationService(repo, llm).evaluate_pending(limit or get_settings().evaluation_batch_size)
    return EvaluationRunOut(**run.__dict__)


def _reply_or_error(repo: MonitoringRepository, message_id: int, user: User) -> Message:
    message = repo.get_message(message_id)
    # Someone else's message looks exactly like a missing one.
    if message is None or message.session.user_id != user.id:
        raise MessageNotFoundError(message_id)
    if message.role != "assistant":
        raise HTTPException(status_code=400, detail="Feedback can only be given on MoodGPT's replies.")
    return message


@router.put("/messages/{message_id}/feedback", response_model=FeedbackOut)
def set_feedback(
    message_id: int, body: FeedbackIn,
    repo: MonitoringRepository = Depends(get_monitoring_repository), user: User = Depends(get_current_user),
):
    message = _reply_or_error(repo, message_id, user)
    feedback = repo.set_feedback(message, body.rating, body.comment)
    return FeedbackOut(message_id=message_id, rating=feedback.rating, comment=feedback.comment)


@router.delete("/messages/{message_id}/feedback", status_code=status.HTTP_204_NO_CONTENT)
def delete_feedback(
    message_id: int,
    repo: MonitoringRepository = Depends(get_monitoring_repository), user: User = Depends(get_current_user),
):
    repo.delete_feedback(_reply_or_error(repo, message_id, user))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
