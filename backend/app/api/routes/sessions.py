"""Chat sessions API: create/list/rename/delete chats and send messages.

    POST   /api/sessions                    create a chat
    GET    /api/sessions                    list chats (most recent first)
    GET    /api/sessions/{id}               one chat with all its messages
    PATCH  /api/sessions/{id}               rename
    DELETE /api/sessions/{id}               delete (with its messages)
    POST   /api/sessions/{id}/messages      send a message, get the mood-aware reply
    POST   /api/sessions/{id}/messages/stream   the same, but the reply streams in as it's written
    POST   /api/sessions/{id}/messages/{reply_id}/redo/stream
                                            regenerate the latest reply, or edit its message
                                            and resend (streamed the same way)

Every route needs login and only ever sees the logged-in user's own chats.

Streaming uses Server-Sent Events (SSE): a plain-text format where the server
keeps the response open and writes one event at a time:

    event: token
    data: {"text": "Hello"}
    <blank line>

The events, in order: `mood` (the message's analysis), `status` (only while links
in the message are being read, e.g. "Reading the link…"), many `token`s (pieces of
the reply), then `done` (the saved messages, same shape as the normal endpoint)
or `error` (a safe message and an HTTP-style status, if the AI call failed).
"""
import json
import logging
from collections.abc import Iterator
from dataclasses import asdict

from fastapi import APIRouter, Depends, Response, status
from fastapi.responses import StreamingResponse

from app.api.dependencies import get_chat_repository, get_current_user, get_session_chat_service
from app.core.exceptions import LLMNotConfiguredError, LLMServiceError, SessionNotFoundError
from app.db.repositories import ChatRepository
from app.models.chat import ChatSession
from app.models.user import User
from app.schemas.analysis import AnalyzeResponse
from app.schemas.session import (
    MessageOut,
    RedoRequest,
    SendMessageRequest,
    SendMessageResponse,
    SessionCreate,
    SessionDetail,
    SessionOut,
    SessionUpdate,
)
from app.services.chat_service import ChatService, ExchangeResult, ReadingLinks

logger = logging.getLogger(__name__)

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
    result = service.send_message(session_id, body.message, user_id=user.id, files=[f.to_content() for f in body.files])
    return _exchange_out(result, repo)


@router.post("/{session_id}/messages/stream")
def stream_message(
    session_id: str,
    body: SendMessageRequest,
    service: ChatService = Depends(get_session_chat_service),
    repo: ChatRepository = Depends(get_chat_repository),
    user: User = Depends(get_current_user),
) -> StreamingResponse:
    files = [f.to_content() for f in body.files]
    return _stream_response(service.stream_message(session_id, body.message, user_id=user.id, files=files), repo)


@router.post("/{session_id}/messages/{reply_id}/redo/stream")
def redo_message(
    session_id: str,
    reply_id: int,
    body: RedoRequest | None = None,
    service: ChatService = Depends(get_session_chat_service),
    repo: ChatRepository = Depends(get_chat_repository),
    user: User = Depends(get_current_user),
) -> StreamingResponse:
    """Replace the chat's latest exchange. Only the latest reply can be redone (409 otherwise)."""
    new_message = body.message if body else None
    return _stream_response(service.stream_redo(session_id, reply_id, user_id=user.id, new_message=new_message), repo)


def _stream_response(events: Iterator, repo: ChatRepository) -> StreamingResponse:
    """Turn the chat service's events into a Server-Sent Events response."""
    # Run the first step now, before the response starts: a wrong chat id or models
    # that aren't loaded still give a normal HTTP error (404 / 503). Once streaming
    # has begun the status code is already sent, so later errors become `error` events.
    mood = next(events)

    def event_stream() -> Iterator[str]:
        yield _sse("mood", AnalyzeResponse(**asdict(mood)).model_dump())
        try:
            for item in events:
                if isinstance(item, str):
                    yield _sse("token", {"text": item})
                elif isinstance(item, ReadingLinks):
                    text = "Reading the link…" if item.count == 1 else f"Reading {item.count} links…"
                    yield _sse("status", {"text": text})
                elif isinstance(item, ExchangeResult):
                    yield _sse("done", _exchange_out(item, repo).model_dump(mode="json"))
        except Exception as exc:  # noqa: BLE001  (every failure must reach the browser as an event)
            yield _sse("error", _error_payload(exc))

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        # Don't let browsers or proxies cache or hold back the events.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _exchange_out(result: ExchangeResult, repo: ChatRepository) -> SendMessageResponse:
    return SendMessageResponse(
        session=_session_out(result.session, repo.count_messages(result.session.id)),
        user_message=MessageOut.model_validate(result.user_message),
        assistant_message=MessageOut.model_validate(result.assistant_message),
    )


def _sse(event: str, data: dict) -> str:
    """One Server-Sent Event. JSON keeps newlines in the text from breaking the format."""
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _error_payload(exc: Exception) -> dict:
    """The same safe messages main.py's error handlers give, as event data."""
    if isinstance(exc, LLMServiceError):
        return {"detail": exc.user_message, "status": exc.status_code}
    if isinstance(exc, LLMNotConfiguredError):
        return {"detail": "The LLM is not configured. Add your settings to backend/.env and restart the backend.", "status": 503}
    if isinstance(exc, SessionNotFoundError):   # the chat was deleted while the reply was being written
        return {"detail": "Chat session not found.", "status": 404}
    logger.exception("Unhandled error while streaming a reply")
    return {"detail": "Internal server error", "status": 500}
