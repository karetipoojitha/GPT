"""Chat sessions API: create/list/rename/delete chats and send messages.

    POST   /api/sessions                    create a chat
    GET    /api/sessions                    list chats (most recent first)
    GET    /api/sessions/{id}               one chat with all its messages
    PATCH  /api/sessions/{id}               rename
    DELETE /api/sessions/{id}               delete (with its messages)
    POST   /api/sessions/{id}/messages      send a message, get the mood-aware reply

Every route needs login and only ever sees the logged-in user's own chats.
"""
from fastapi import APIRouter, Depends, Response, status

from app.api.dependencies import get_chat_repository, get_current_user, get_session_chat_service
from app.core.exceptions import SessionNotFoundError
from app.db.repositories import ChatRepository
from app.models.chat import ChatSession
from app.models.user import User
from app.schemas.session import (
    MessageOut,
    SendMessageRequest,
    SendMessageResponse,
    SessionCreate,
    SessionDetail,
    SessionOut,
    SessionUpdate,
)
from app.services.chat_service import ChatService

router = APIRouter(prefix="/sessions", tags=["sessions"])


def _get_or_404(repo: ChatRepository, session_id: str, user: User) -> ChatSession:
    session = repo.get_session(session_id, user.id)   # someone else's chat → 404, as if missing
    if session is None:
        raise SessionNotFoundError(session_id)
    return session


def _session_out(session: ChatSession, message_count: int) -> SessionOut:
    return SessionOut.model_validate(session).model_copy(update={"message_count": message_count})


@router.post("", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
def create_session(
    body: SessionCreate | None = None,
    repo: ChatRepository = Depends(get_chat_repository),
    user: User = Depends(get_current_user),
):
    session = repo.create_session(body.title if body else None, user_id=user.id)
    return _session_out(session, 0)


@router.get("", response_model=list[SessionOut])
def list_sessions(repo: ChatRepository = Depends(get_chat_repository), user: User = Depends(get_current_user)):
    return [_session_out(s, n) for s, n in repo.list_sessions(user_id=user.id)]


@router.get("/{session_id}", response_model=SessionDetail)
def get_session(session_id: str, repo: ChatRepository = Depends(get_chat_repository), user: User = Depends(get_current_user)):
    session = _get_or_404(repo, session_id, user)
    messages = repo.list_messages(session_id)
    return SessionDetail(
        **_session_out(session, len(messages)).model_dump(),
        messages=[MessageOut.model_validate(m) for m in messages],
    )


@router.patch("/{session_id}", response_model=SessionOut)
def rename_session(
    session_id: str, body: SessionUpdate,
    repo: ChatRepository = Depends(get_chat_repository), user: User = Depends(get_current_user),
):
    session = repo.rename_session(_get_or_404(repo, session_id, user), body.title)
    return _session_out(session, repo.count_messages(session_id))


@router.delete("/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(session_id: str, repo: ChatRepository = Depends(get_chat_repository), user: User = Depends(get_current_user)):
    repo.delete_session(_get_or_404(repo, session_id, user))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# Plain `def`: the models, the LLM call and SQLite are all blocking.
@router.post("/{session_id}/messages", response_model=SendMessageResponse)
def send_message(
    session_id: str,
    body: SendMessageRequest,
    service: ChatService = Depends(get_session_chat_service),
    repo: ChatRepository = Depends(get_chat_repository),
    user: User = Depends(get_current_user),
):
    result = service.send_message(session_id, body.message, user_id=user.id)
    return SendMessageResponse(
        session=_session_out(result.session, repo.count_messages(session_id)),
        user_message=MessageOut.model_validate(result.user_message),
        assistant_message=MessageOut.model_validate(result.assistant_message),
    )
