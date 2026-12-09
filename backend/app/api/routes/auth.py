"""Login and account API.

    GET    /api/auth/status          is setup needed? who is logged in? (never fails)
    POST   /api/auth/setup           create the first account (admin) and log in
    POST   /api/auth/login           {"username", "password"} → sets the login cookie
    POST   /api/auth/logout          ends this browser's login
    PUT    /api/auth/password        change your own password

    Admin only:
    GET    /api/users                every account with its number of chats
    POST   /api/users                create an account
    PUT    /api/users/{id}/password  set a new password for someone (logs them out)
    DELETE /api/users/{id}           delete an account and its chats
"""
from fastapi import APIRouter, Depends, Request, Response, status

from app.api.dependencies import (
    SESSION_COOKIE,
    get_admin_user,
    get_auth_service,
    get_chat_repository,
    get_current_session,
    get_current_user,
)
from app.core.config import get_settings
from app.db.repositories import ChatRepository
from app.models.user import AuthSession, User
from app.schemas.auth import AuthStatus, LoginRequest, NewAccount, PasswordChange, PasswordReset, UserOut, UserWithStats
from app.services.auth_service import AuthService, LoginResult

router = APIRouter(tags=["auth"])


def _set_cookie(response: Response, result: LoginResult) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        result.token,
        max_age=result.max_age,
        httponly=True,                       # JavaScript can't read it, so scripts can't steal it
        samesite="lax",                      # not sent with requests started by other websites
        secure=get_settings().cookie_secure,  # HTTPS only, when enabled
        path="/",
    )


# ---------- everyone ----------
@router.get("/auth/status", response_model=AuthStatus)
def auth_status(request: Request, auth: AuthService = Depends(get_auth_service)):
    found = auth.user_for_token(request.cookies.get(SESSION_COOKIE))
    return AuthStatus(setup_needed=auth.setup_needed(), user=UserOut.model_validate(found[0]) if found else None)


@router.post("/auth/setup", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def setup(body: NewAccount, response: Response, auth: AuthService = Depends(get_auth_service)):
    result = auth.setup_admin(body.username, body.password)
    _set_cookie(response, result)
    return result.user


@router.post("/auth/login", response_model=UserOut)
def login(body: LoginRequest, response: Response, auth: AuthService = Depends(get_auth_service)):
    result = auth.login(body.username.strip(), body.password)
    _set_cookie(response, result)
    return result.user


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    auth_session: AuthSession = Depends(get_current_session),
    auth: AuthService = Depends(get_auth_service),
):
    auth.logout(auth_session)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response


@router.put("/auth/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    body: PasswordChange,
    auth_session: AuthSession = Depends(get_current_session),
    auth: AuthService = Depends(get_auth_service),
):
    auth.change_password(auth_session.user, body.current_password, body.new_password, auth_session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------- admin ----------
@router.get("/users", response_model=list[UserWithStats])
def list_users(_: User = Depends(get_admin_user), auth: AuthService = Depends(get_auth_service)):
    return [
        UserWithStats.model_validate(user).model_copy(update={"chats": chats})
        for user, chats in auth.users.list_users()
    ]


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(body: NewAccount, admin: User = Depends(get_admin_user), auth: AuthService = Depends(get_auth_service)):
    return auth.create_user(admin, body.username, body.password, body.is_admin)


@router.put("/users/{user_id}/password", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(
    user_id: int, body: PasswordReset,
    admin: User = Depends(get_admin_user), auth: AuthService = Depends(get_auth_service),
):
    auth.reset_password(admin, user_id, body.new_password)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: int,
    admin: User = Depends(get_admin_user),
    auth: AuthService = Depends(get_auth_service),
    chats: ChatRepository = Depends(get_chat_repository),
):
    auth.delete_user(admin, user_id, chats)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
