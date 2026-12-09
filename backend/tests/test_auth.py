"""Login tests with real cookies: setup, login, lockout, permissions, isolation between users."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.security import hash_password, verify_password
from app.db.database import get_db, utcnow
from app.db.repositories import ChatRepository
from app.main import app
from app.models.chat import ChatSession, Message
from app.models.user import AuthSession, User
from app.services.auth_service import MAX_FAILURES, login_throttle

pytestmark = pytest.mark.no_auto_login   # these tests log in for real

ADMIN = {"username": "Priya", "password": "admin-pass-123"}
BOB = {"username": "bob", "password": "bob-pass-123"}


@pytest.fixture(autouse=True)
def fresh_throttle():
    login_throttle._failures.clear()
    yield
    login_throttle._failures.clear()


@pytest.fixture
def make_client(db_session):
    """Each TestClient is a separate 'browser' with its own cookies."""
    app.dependency_overrides[get_db] = lambda: db_session
    yield lambda: TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def admin(make_client):
    client = make_client()
    assert client.post("/api/auth/setup", json=ADMIN).status_code == 201
    return client


@pytest.fixture
def bob(admin, make_client):
    assert admin.post("/api/users", json=BOB).status_code == 201
    client = make_client()
    assert client.post("/api/auth/login", json=BOB).status_code == 200
    return client


# ---------- passwords ----------
def test_passwords_are_hashed_with_salt():
    a, b = hash_password("same-password"), hash_password("same-password")
    assert a != b and a.startswith("scrypt$")              # random salt: different hashes
    assert verify_password("same-password", a) and not verify_password("other", a)
    assert verify_password("x", "not-a-real-hash") is False


# ---------- first-admin setup ----------
def test_setup_creates_admin_logs_in_and_adopts_old_chats(make_client, db_session):
    ChatRepository(db_session).create_session("Chat from before login")
    client = make_client()
    assert client.get("/api/auth/status").json() == {"setup_needed": True, "user": None}

    response = client.post("/api/auth/setup", json=ADMIN)
    assert response.status_code == 201
    assert response.json()["username"] == "priya"           # stored in lowercase
    assert response.json()["is_admin"] is True

    status = client.get("/api/auth/status").json()
    assert status["setup_needed"] is False and status["user"]["username"] == "priya"
    assert [s["title"] for s in client.get("/api/sessions").json()] == ["Chat from before login"]


def test_setup_only_works_once(admin, make_client):
    response = make_client().post("/api/auth/setup", json={"username": "mallory", "password": "x" * 10})
    assert response.status_code == 409


def test_cookie_is_httponly_and_token_is_stored_hashed(make_client, db_session):
    response = make_client().post("/api/auth/setup", json=ADMIN)
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    token = response.cookies["moodgpt_session"]
    stored = db_session.query(AuthSession).one()
    assert stored.token_hash != token and len(stored.token_hash) == 64   # sha256, not the token
    user = db_session.query(User).one()
    assert ADMIN["password"] not in user.password_hash


# ---------- login required ----------
@pytest.mark.parametrize(
    ("method", "path"),
    [("get", "/api/sessions"), ("post", "/api/sessions"), ("get", "/api/dashboard"),
     ("get", "/api/monitoring"), ("post", "/api/analyze"), ("post", "/api/reply"), ("get", "/api/users")],
)
def test_everything_needs_login(make_client, method, path):
    client = make_client()
    response = client.get(path) if method == "get" else client.post(path, json={})
    assert response.status_code == 401
    assert response.json()["detail"] == "Please log in."


def test_health_stays_public(make_client):
    assert make_client().get("/api/health").status_code == 200


# ---------- login / logout ----------
def test_login_errors_do_not_reveal_which_usernames_exist(admin, make_client):
    client = make_client()
    wrong_password = client.post("/api/auth/login", json={"username": "priya", "password": "nope-nope"})
    unknown_user = client.post("/api/auth/login", json={"username": "ghost", "password": "nope-nope"})
    assert wrong_password.status_code == unknown_user.status_code == 401
    assert wrong_password.json() == unknown_user.json() == {"detail": "Wrong username or password."}


def test_login_is_case_insensitive_and_logout_ends_the_session(admin, make_client):
    client = make_client()
    assert client.post("/api/auth/login", json={"username": "PRIYA", "password": ADMIN["password"]}).status_code == 200
    assert client.get("/api/sessions").status_code == 200
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/sessions").status_code == 401


def test_too_many_wrong_passwords_lock_the_username(admin, make_client):
    client = make_client()
    for _ in range(MAX_FAILURES):
        client.post("/api/auth/login", json={"username": "priya", "password": "wrong-pass"})
    locked = client.post("/api/auth/login", json=ADMIN)       # even the right password
    assert locked.status_code == 429


def test_expired_login_is_rejected(admin, db_session):
    session = db_session.query(AuthSession).one()
    session.expires_at = utcnow() - timedelta(minutes=1)
    db_session.commit()
    assert admin.get("/api/sessions").status_code == 401
    assert db_session.query(AuthSession).count() == 0          # cleaned up


# ---------- users can't see each other's data ----------
def test_users_only_see_their_own_chats(admin, bob, db_session):
    admin_chat = admin.post("/api/sessions", json={"title": "Admin's chat"}).json()
    bob.post("/api/sessions", json={"title": "Bob's chat"})

    assert [s["title"] for s in bob.get("/api/sessions").json()] == ["Bob's chat"]
    assert [s["title"] for s in admin.get("/api/sessions").json()] == ["Admin's chat"]
    # Someone else's chat looks like it doesn't exist.
    assert bob.get(f"/api/sessions/{admin_chat['id']}").status_code == 404
    assert bob.patch(f"/api/sessions/{admin_chat['id']}", json={"title": "hacked"}).status_code == 404
    assert bob.delete(f"/api/sessions/{admin_chat['id']}").status_code == 404
    assert bob.post(f"/api/sessions/{admin_chat['id']}/messages", json={"message": "hi"}).status_code == 404
    assert bob.get("/api/dashboard", params={"session_id": admin_chat["id"]}).status_code == 404


def test_users_cannot_rate_or_count_each_others_replies(admin, bob, db_session):
    chat = db_session.get(ChatSession, admin.post("/api/sessions").json()["id"])
    ChatRepository(db_session).add_exchange(
        chat,
        Message(role="user", content="hi", sentiment="Positive", emotion="Happy"),
        Message(role="assistant", content="hello there, how can I help?"),
    )
    reply_id = chat.messages[1].id
    assert bob.put(f"/api/messages/{reply_id}/feedback", json={"rating": -1}).status_code == 404
    assert admin.put(f"/api/messages/{reply_id}/feedback", json={"rating": 1}).status_code == 200
    assert bob.get("/api/dashboard").json()["total_messages"] == 0
    assert admin.get("/api/dashboard").json()["total_messages"] == 1


# ---------- admin only ----------
def test_regular_users_cannot_use_admin_pages(bob):
    assert bob.get("/api/monitoring").status_code == 403
    assert bob.post("/api/monitoring/evaluate").status_code == 403
    assert bob.get("/api/users").status_code == 403
    assert bob.post("/api/users", json={"username": "eve", "password": "x" * 10}).status_code == 403


def test_admin_manages_accounts(admin, bob, db_session):
    users = admin.get("/api/users").json()
    assert [(u["username"], u["is_admin"]) for u in users] == [("priya", True), ("bob", False)]

    # Usernames are unique regardless of case; bad input is rejected.
    assert admin.post("/api/users", json={"username": "BOB", "password": "x" * 10}).status_code == 409
    assert admin.post("/api/users", json={"username": "a", "password": "x" * 10}).status_code == 422
    assert admin.post("/api/users", json={"username": "carol", "password": "short"}).status_code == 422

    bob_id = users[1]["id"]
    assert admin.put(f"/api/users/{bob_id}/password", json={"new_password": "brand-new-pass"}).status_code == 204
    assert bob.get("/api/sessions").status_code == 401            # logged out by the reset

    admin_id = users[0]["id"]
    assert admin.delete(f"/api/users/{admin_id}").status_code == 400   # can't delete yourself


def test_deleting_a_user_deletes_their_chats(admin, bob, db_session):
    bob.post("/api/sessions", json={"title": "Bob's chat"})
    bob_id = admin.get("/api/users").json()[1]["id"]
    assert admin.delete(f"/api/users/{bob_id}").status_code == 204
    assert db_session.query(ChatSession).filter_by(title="Bob's chat").count() == 0
    assert admin.delete(f"/api/users/{bob_id}").status_code == 404


# ---------- change own password ----------
def test_change_password(admin, make_client, db_session):
    other_browser = make_client()
    other_browser.post("/api/auth/login", json=ADMIN)

    wrong = admin.put("/api/auth/password", json={"current_password": "nope", "new_password": "new-pass-456"})
    assert wrong.status_code == 400
    ok = admin.put("/api/auth/password", json={"current_password": ADMIN["password"], "new_password": "new-pass-456"})
    assert ok.status_code == 204

    assert admin.get("/api/sessions").status_code == 200            # this browser stays logged in
    assert other_browser.get("/api/sessions").status_code == 401    # other browsers are logged out
    relogin = make_client().post("/api/auth/login", json={"username": "priya", "password": "new-pass-456"})
    assert relogin.status_code == 200
