"""Request and response models for /auth. No response model ever contains a password or hash."""

from __future__ import annotations

import re
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

# A pragmatic format check (no extra dependency); the address is only ever used as a login name.
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_PASSWORD_LENGTH = 128  # bounds the work Argon2 does for one request

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=500)]


def validate_new_password(value: str) -> str:
    if len(value) < 12:
        raise ValueError("Password must be at least 12 characters.")
    if len(value) > MAX_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at most {MAX_PASSWORD_LENGTH} characters.")
    if not any(c.isdigit() for c in value) or not any(c.isalpha() for c in value):
        raise ValueError("Password must contain at least one letter and one digit.")
    return value


def normalise_email(value: str) -> str:
    value = value.strip().lower()
    if len(value) > 254 or not EMAIL_PATTERN.match(value):
        raise ValueError("Enter a valid email address.")
    return value


class SignUpRequest(BaseModel):
    # Unknown fields (for example "role") are rejected: people cannot pick their own role.
    model_config = ConfigDict(extra="forbid")

    name: Name
    email: str
    password: str
    reason: Reason

    _email = field_validator("email")(normalise_email)
    _password = field_validator("password")(validate_new_password)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(max_length=254)
    # Not checked against the sign-up rules: a login must say "incorrect", never "too short".
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)

    @field_validator("email")
    @classmethod
    def _lower(cls, value: str) -> str:
        return value.strip().lower()


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
    new_password: str

    _new_password = field_validator("new_password")(validate_new_password)


class AuthResponse(BaseModel):
    id: int
    name: str
    email: str
    role: str | None
    status: str


class TokenRefreshResponse(AuthResponse):
    pass


class SignUpResponse(BaseModel):
    id: int
    name: str
    email: str
    status: str


class MessageResponse(BaseModel):
    message: str


class UpdateMeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name


class ForgotPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(max_length=254)

    @field_validator("email")
    @classmethod
    def _normalise(cls, value: str) -> str:
        return normalise_email(value)


class ResetPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=1, max_length=256)
    new_password: str

    _new_password = field_validator("new_password")(validate_new_password)
