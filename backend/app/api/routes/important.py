"""Important messages: star any message and find them all in one place.

    PUT /api/messages/{id}/important   {"important": true | false}   star / unstar
    GET /api/important                 every starred message, most recently starred first

Any user, on their own messages only (someone else's message looks like a missing one: 404).
"""
from fastapi import APIRouter, Depends

from app.api.dependencies import get_chat_repository, get_current_user
from app.core.exceptions import MessageNotFoundError
from app.db.repositories import ChatRepository
from app.models.user import User
from app.schemas.important import ImportantIn, ImportantItem, ImportantOut

router = APIRouter(tags=["important"])


@router.put("/messages/{message_id}/important", response_model=ImportantOut)
def set_important(
    message_id: int, body: ImportantIn,
    repo: ChatRepository = Depends(get_chat_repository), user: User = Depends(get_current_user),
):
    message = repo.get_message(message_id, user.id)
    if message is None:
        raise MessageNotFoundError(message_id)
    repo.set_important(message, body.important)
    return ImportantOut(message_id=message.id, important=message.important)


@router.get("/important", response_model=list[ImportantItem])
def list_important(repo: ChatRepository = Depends(get_chat_repository), user: User = Depends(get_current_user)):
    return [
        ImportantItem(
            message_id=m.id, session_id=m.session_id, session_title=title, role=m.role,
            content=m.content, created_at=m.created_at, important_at=m.important_at, emotion=m.emotion,
        )
        for m, title in repo.list_important(user.id)
    ]
