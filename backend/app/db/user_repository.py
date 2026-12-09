"""Repository for accounts and login sessions."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AuthError
from app.db.database import utcnow
from app.models.chat import ChatSession
from app.models.user import AuthSession, User


class UserRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    # ---------- users ----------
    def count_users(self) -> int:
        return self.db.scalar(select(func.count(User.id))) or 0

    def get(self, user_id: int) -> User | None:
        return self.db.get(User, user_id)

    def by_username(self, username: str) -> User | None:
        return self.db.scalars(select(User).where(User.username == username.lower())).first()

    def list_users(self) -> list[tuple[User, int]]:
        """All users with their number of chats, oldest account first."""
        counts = (
            select(ChatSession.user_id, func.count(ChatSession.id).label("n"))
            .group_by(ChatSession.user_id)
            .subquery()
        )
        stmt = (
            select(User, func.coalesce(counts.c.n, 0))
            .outerjoin(counts, counts.c.user_id == User.id)
            .order_by(User.id)
        )
        return [(row[0], row[1]) for row in self.db.execute(stmt)]

    def create(self, username: str, password_hash: str, is_admin: bool = False) -> User:
        user = User(username=username.lower(), password_hash=password_hash, is_admin=is_admin)
        self.db.add(user)
        try:
            self.db.commit()
        except IntegrityError as exc:   # username taken (also catches two sign-ups racing)
            self.db.rollback()
            raise AuthError("That username is already taken.", 409) from exc
        return user

    def set_password(self, user: User, password_hash: str) -> None:
        user.password_hash = password_hash
        self.db.commit()

    def delete(self, user: User) -> None:
        self.db.delete(user)
        self.db.commit()

    def adopt_ownerless_chats(self, user: User) -> int:
        """Give chats saved before login existed to this user. Returns how many."""
        result = self.db.execute(
            update(ChatSession).where(ChatSession.user_id.is_(None)).values(user_id=user.id)
        )
        self.db.commit()
        return result.rowcount or 0

    # ---------- login sessions ----------
    def add_session(self, user: User, token_hash: str, expires_at: datetime) -> AuthSession:
        session = AuthSession(user=user, token_hash=token_hash, expires_at=expires_at)
        user.last_login_at = utcnow()
        self.db.add(session)
        self.db.commit()
        return session

    def session_by_token_hash(self, token_hash: str) -> AuthSession | None:
        return self.db.scalars(select(AuthSession).where(AuthSession.token_hash == token_hash)).first()

    def delete_session(self, auth_session: AuthSession) -> None:
        self.db.delete(auth_session)
        self.db.commit()

    def delete_sessions_of(self, user: User, keep_id: int | None = None) -> None:
        """Log a user out everywhere (optionally except the current browser)."""
        stmt = delete(AuthSession).where(AuthSession.user_id == user.id)
        if keep_id is not None:
            stmt = stmt.where(AuthSession.id != keep_id)
        self.db.execute(stmt)
        self.db.commit()

    def delete_expired_sessions(self) -> None:
        self.db.execute(delete(AuthSession).where(AuthSession.expires_at < utcnow()))
        self.db.commit()
