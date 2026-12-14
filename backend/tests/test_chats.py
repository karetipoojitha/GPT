"""Chat database (db/chats.py) + memory tests against an in-memory SQLite database."""
from app.db.chats import ChatRepository
from app.models.chat import ChatSession, Message
from app.services.chat.memory_service import MemoryService


def add_turns(repo: ChatRepository, session: ChatSession, n: int) -> None:
    for i in range(n):
        repo.add_exchange(
            session,
            Message(role="user", content=f"question {i}"),
            Message(role="assistant", content=f"answer {i}"),
        )


def test_create_and_get_session(db_session):
    repo = ChatRepository(db_session)
    session = repo.create_session()
    assert session.title == "New chat"
    assert len(session.id) == 36                       # UUID
    assert repo.get_session(session.id) is session
    assert repo.get_session("does-not-exist") is None


def test_list_sessions_newest_first_with_counts(db_session):
    repo = ChatRepository(db_session)
    first = repo.create_session("first")
    second = repo.create_session("second")
    add_turns(repo, first, 2)                           # activity moves "first" to the top
    listed = repo.list_sessions()
    assert [(s.title, n) for s, n in listed] == [("first", 4), ("second", 0)]


def test_delete_session_removes_its_messages(db_session):
    repo = ChatRepository(db_session)
    session = repo.create_session()
    add_turns(repo, session, 3)
    repo.delete_session(session)
    assert db_session.query(Message).count() == 0


def test_memory_returns_last_n_in_order(db_session):
    repo = ChatRepository(db_session)
    session = repo.create_session()
    add_turns(repo, session, 8)                         # 16 messages
    history = MemoryService(repo, window=4).get_history(session.id)
    assert [(t.role, t.content) for t in history] == [
        ("user", "question 6"), ("assistant", "answer 6"),
        ("user", "question 7"), ("assistant", "answer 7"),
    ]


def test_memory_is_isolated_per_session(db_session):
    repo = ChatRepository(db_session)
    a, b = repo.create_session(), repo.create_session()
    add_turns(repo, a, 2)
    assert MemoryService(repo, window=10).get_history(b.id) == []
