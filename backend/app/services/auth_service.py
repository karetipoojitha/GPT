"""Accounts and login: first-admin setup, login/logout, passwords, admin user management.

Rules
  - The very first account is created through "setup" and becomes the admin. It also
    receives every chat that was saved before login existed.
  - After that, only an admin can create accounts.
  - Too many wrong passwords for one username lock it for a while (brute-force protection).
"""
from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import timedelta

from app.core.config import Settings
from app.core.exceptions import AuthError, ForbiddenError
from app.core.security import DUMMY_HASH, hash_password, hash_token, new_token, verify_password
from app.db.database import utcnow
from app.db.repositories import ChatRepository
from app.db.user_repository import UserRepository
from app.models.user import AuthSession, User

logger = logging.getLogger(__name__)

MAX_FAILURES = 5                 # wrong passwords allowed...
FAILURE_WINDOW_SECONDS = 15 * 60  # ...within 15 minutes, then the username is locked for the rest of it


class LoginThrottle:
    """Remembers recent failed logins per username, in memory.

    In memory is enough for one backend process; it resets when the server restarts.
    """

    def __init__(self) -> None:
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _recent(self, key: str, now: float) -> deque[float]:
        attempts = self._failures[key]
        while attempts and now - attempts[0] > FAILURE_WINDOW_SECONDS:
            attempts.popleft()
        return attempts

    def is_locked(self, key: str) -> bool:
        with self._lock:
            return len(self._recent(key, time.monotonic())) >= MAX_FAILURES

    def record_failure(self, key: str) -> None:
        with self._lock:
            now = time.monotonic()
            self._recent(key, now).append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)


login_throttle = LoginThrottle()


@dataclass
class LoginResult:
    user: User
    token: str          # goes into the cookie; never stored
    max_age: int        # cookie lifetime in seconds


class AuthService:
    def __init__(self, users: UserRepository, settings: Settings, throttle: LoginThrottle = login_throttle) -> None:
        self.users = users
        self.settings = settings
        self.throttle = throttle

    # ---------- setup & login ----------
    def setup_needed(self) -> bool:
        return self.users.count_users() == 0

    def setup_admin(self, username: str, password: str) -> LoginResult:
        """Create the first account (admin). Only allowed while there are no accounts."""
        if not self.setup_needed():
            raise AuthError("MoodGPT is already set up. Please log in.", 409)
        admin = self.users.create(username, hash_password(password), is_admin=True)
        adopted = self.users.adopt_ownerless_chats(admin)
        logger.info("Admin account created; %d earlier chats assigned to it", adopted)
        return self._start_session(admin)

    def login(self, username: str, password: str) -> LoginResult:
        key = username.lower()
        if self.throttle.is_locked(key):
            raise AuthError("Too many wrong passwords. Please wait 15 minutes and try again.", 429)
        user = self.users.by_username(key)
        # Always run one password check, so an unknown username takes as long as a wrong password.
        valid = verify_password(password, user.password_hash if user else DUMMY_HASH)
        if user is None or not valid:
            self.throttle.record_failure(key)
            # The same message for both cases: don't reveal which usernames exist.
            raise AuthError("Wrong username or password.", 401)
        self.throttle.reset(key)
        self.users.delete_expired_sessions()
        return self._start_session(user)

    def _start_session(self, user: User) -> LoginResult:
        token = new_token()
        lifetime = timedelta(days=self.settings.session_days)
        self.users.add_session(user, hash_token(token), utcnow() + lifetime)
        return LoginResult(user=user, token=token, max_age=int(lifetime.total_seconds()))

    def user_for_token(self, token: str | None) -> tuple[User, AuthSession] | None:
        """The logged-in user for a cookie value, or None if missing/unknown/expired."""
        if not token:
            return None
        auth_session = self.users.session_by_token_hash(hash_token(token))
        if auth_session is None:
            return None
        if auth_session.expires_at <= utcnow():
            self.users.delete_session(auth_session)
            return None
        return auth_session.user, auth_session

    def logout(self, auth_session: AuthSession) -> None:
        self.users.delete_session(auth_session)

    # ---------- passwords ----------
    def change_password(self, user: User, current: str, new: str, auth_session: AuthSession) -> None:
        if not verify_password(current, user.password_hash):
            raise AuthError("Your current password is wrong.", 400)
        self.users.set_password(user, hash_password(new))
        # Other browsers logged in with the old password are logged out; this one stays.
        self.users.delete_sessions_of(user, keep_id=auth_session.id)

    # ---------- admin: manage accounts ----------
    def create_user(self, admin: User, username: str, password: str, is_admin: bool) -> User:
        self._require_admin(admin)
        return self.users.create(username, hash_password(password), is_admin=is_admin)

    def reset_password(self, admin: User, user_id: int, new_password: str) -> User:
        self._require_admin(admin)
        user = self._get_user(user_id)
        self.users.set_password(user, hash_password(new_password))
        self.users.delete_sessions_of(user)   # they must log in again with the new password
        return user

    def delete_user(self, admin: User, user_id: int, chats: ChatRepository) -> None:
        self._require_admin(admin)
        user = self._get_user(user_id)
        if user.id == admin.id:
            raise AuthError("You can't delete your own account.", 400)
        # Delete their chats through the chat repository, so the LLM call log is kept (unlinked).
        for session, _ in chats.list_sessions(user_id=user.id, limit=None):
            chats.delete_session(session)
        self.users.delete(user)

    def _get_user(self, user_id: int) -> User:
        user = self.users.get(user_id)
        if user is None:
            raise AuthError("User not found.", 404)
        return user

    @staticmethod
    def _require_admin(user: User) -> None:
        if not user.is_admin:
            raise ForbiddenError()
