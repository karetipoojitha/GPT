"""Set a new password for any account from the command line.

Use it when the admin has forgotten their password (nobody else can reset it in the app).
It needs access to the database file, so only someone with access to this computer can run it.

    cd backend
    python scripts/reset_password.py <username>

The new password is typed twice and never shown. All of that user's logins are ended.
"""
from __future__ import annotations

import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # so `app` can be imported

from app.core.security import hash_password  # noqa: E402
from app.db.database import SessionLocal, init_db  # noqa: E402
from app.db.user_repository import UserRepository  # noqa: E402
from app.schemas.auth import check_password  # noqa: E402


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    init_db()
    with SessionLocal() as db:
        users = UserRepository(db)
        user = users.by_username(sys.argv[1])
        if user is None:
            names = ", ".join(u.username for u, _ in users.list_users()) or "none yet"
            print(f"No account called '{sys.argv[1]}'. Accounts: {names}")
            return 1
        password = getpass.getpass(f"New password for {user.username}: ")
        if password != getpass.getpass("Repeat it: "):
            print("The passwords don't match. Nothing was changed.")
            return 1
        try:
            check_password(password)
        except ValueError as exc:
            print(f"{exc}. Nothing was changed.")
            return 1
        users.set_password(user, hash_password(password))
        users.delete_sessions_of(user)
        print(f"Password changed for {user.username}. They can log in with it now.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
