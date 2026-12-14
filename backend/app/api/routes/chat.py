"""Mood-aware reply endpoint (stateless in Phase 3: nothing is saved yet)."""
from dataclasses import asdict

from fastapi import APIRouter, Depends

from app.api.dependencies import get_chat_service, get_current_user
from app.core.config import get_settings
from app.models.user import User
from app.schemas.analysis import AnalyzeResponse
from app.schemas.chat import ReplyMetrics, ReplyRequest, ReplyResponse
from app.services.chat.chat_service import ChatService
from app.services.chat.llm_service import ChatTurn

router = APIRouter(tags=["chat"])


# Plain `def`: both the models and the Azure call block, so run in a worker thread.
@router.post("/reply", response_model=ReplyResponse)
def reply(
    request: ReplyRequest,
    service: ChatService = Depends(get_chat_service),
    _: User = Depends(get_current_user),   # login required: every reply costs LLM quota
) -> ReplyResponse:
    # Conversation memory window: only the most recent N turns are sent.
    window = get_settings().memory_window
    history = [ChatTurn(m.role, m.content) for m in request.history[-window:]]

    result = service.respond(request.message, history)
    return ReplyResponse(
        reply=result.reply.content,
        mood=AnalyzeResponse(**asdict(result.mood)),
        metrics=ReplyMetrics(
            latency_ms=result.reply.latency_ms,
            prompt_tokens=result.reply.prompt_tokens,
            completion_tokens=result.reply.completion_tokens,
            total_tokens=result.reply.total_tokens,
            model=result.reply.model,
        ),
        support_type=result.support_type,
    )
