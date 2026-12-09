"""Schemas for login, accounts and passwords."""
import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

USERNAME_RULE = re.compile(r"^[a-z0-9._-]{3,32}$")
MIN_PASSWORD, MAX_PASSWORD = 8, 128


def clean_username(value: str) -> str:
    value = value.strip().lower()
    if not USERNAME_RULE.match(value):
        raise ValueError("Username must be 3-32 characters: letters, numbers, dots, dashes or underscores")
    return value


def check_password(value: str) -> str:
    if len(value) < MIN_PASSWORD:
        raise ValueError(f"Password must be at least {MIN_PASSWORD} characters")
    if len(value) > MAX_PASSWORD:
        raise ValueError(f"Password must be at most {MAX_PASSWORD} characters")
    if not value.strip():
        raise ValueError("Password must not be only spaces")
    return value


class LoginRequest(BaseModel):
    username: str = Field(..., max_length=64)
    password: str = Field(..., max_length=MAX_PASSWORD)


class NewAccount(BaseModel):
    """First-admin setup, and accounts created by an admin."""

    username: str
    password: str
    is_admin: bool = False

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        return clean_username(value)

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        return check_password(value)


class PasswordChange(BaseModel):
    current_password: str = Field(..., max_length=MAX_PASSWORD)
    new_password: str

    @field_validator("new_password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        return check_password(value)


class PasswordReset(BaseModel):
    new_password: str

    @field_validator("new_password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        return check_password(value)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    is_admin: bool
    created_at: datetime
    last_login_at: datetime | None = None


class UserWithStats(UserOut):
    chats: int = 0


class AuthStatus(BaseModel):
    setup_needed: bool = Field(description="True until the first (admin) account exists")
    user: UserOut | None = None
