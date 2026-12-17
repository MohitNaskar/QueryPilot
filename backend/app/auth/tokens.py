"""Access tokens (JWT), refresh tokens and the cookies that carry them."""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from starlette.responses import Response

from app.core.config import settings
from app.models.app import User

ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"
# The refresh cookie is only sent to the refresh endpoint.
REFRESH_COOKIE_PATH = "/auth/refresh"
MIN_SECRET_LENGTH = 32


def _signing_key() -> str:
    key = settings.secret_key.get_secret_value()
    if len(key) < MIN_SECRET_LENGTH:
        raise RuntimeError(f"SECRET_KEY must be set to at least {MIN_SECRET_LENGTH} characters to sign tokens.")
    return key


# ---------------------------------------------------------------------------
# Access token
# ---------------------------------------------------------------------------


def create_access_token(user: User) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user.id),
        "role": user.role,
        "status": user.status,
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_expire_minutes),
    }
    return jwt.encode(payload, _signing_key(), algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    """Return the payload of a valid access token.

    Raises jwt.ExpiredSignatureError for an expired token and jwt.InvalidTokenError for anything else
    (bad signature, wrong algorithm, missing claims, or a token that is not an access token).
    """
    payload = jwt.decode(
        token,
        _signing_key(),
        algorithms=[settings.jwt_algorithm],  # fixed list: never trust the algorithm in the token
        options={"require": ["exp", "iat", "sub"]},
    )
    if payload.get("type") != "access":
        raise jwt.InvalidTokenError("Not an access token.")
    return payload


# ---------------------------------------------------------------------------
# Refresh token
# ---------------------------------------------------------------------------


def hash_refresh_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def create_refresh_token() -> tuple[str, str]:
    """Return (raw, hashed). Only the raw value goes to the cookie; only the hash is stored."""
    raw = secrets.token_urlsafe(32)
    return raw, hash_refresh_token(raw)


def refresh_token_expiry() -> datetime:
    return datetime.now(UTC) + timedelta(days=settings.refresh_token_expire_days)


# ---------------------------------------------------------------------------
# Cookies
# ---------------------------------------------------------------------------


def _cookie_flags() -> dict[str, Any]:
    # Production runs on HTTPS with a frontend on another site: SameSite=None needs Secure.
    # Local development uses plain HTTP, where Secure cookies would be dropped, so use Lax there.
    secure = settings.app_env != "development"
    return {"httponly": True, "secure": secure, "samesite": "none" if secure else "lax"}


def set_access_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        ACCESS_COOKIE, token, max_age=settings.access_token_expire_minutes * 60, path="/", **_cookie_flags()
    )


def set_refresh_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=settings.refresh_token_expire_days * 24 * 3600,
        path=REFRESH_COOKIE_PATH,
        **_cookie_flags(),
    )


def clear_auth_cookies(response: Response) -> None:
    flags = _cookie_flags()
    response.set_cookie(ACCESS_COOKIE, "", max_age=0, path="/", **flags)
    response.set_cookie(REFRESH_COOKIE, "", max_age=0, path=REFRESH_COOKIE_PATH, **flags)
