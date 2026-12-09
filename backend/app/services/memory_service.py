"""Conversation memory: which earlier messages the LLM gets to see.

Strategy: a sliding window over the last N messages of the session
(MEMORY_WINDOW in .env). Older messages stay in the database and the UI, but
aren't sent to the LLM, which keeps cost and latency predictable.
"""
from __future__ import annotations

from app.db.repositories import ChatRepository
from app.services.llm_service import ChatTurn


class MemoryService:
    def __init__(self, repository: ChatRepository, window: int) -> None:
        self._repo = repository
        self._window = window

    def get_history(self, session_id: str) -> list[ChatTurn]:
        """The last `window` messages of a session, oldest first."""
        messages = self._repo.recent_messages(session_id, self._window)
        return [ChatTurn(role=m.role, content=m.content) for m in messages]
