"""FastAPI dependencies that identify the caller from the access-token cookie."""

from __future__ import annotations

from collections.abc import Callable

import jwt
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.auth.tokens import ACCESS_COOKIE, decode_access_token
from app.database.connection import get_app_session
from app.models.app import User


def get_current_user(request: Request, db: Session = Depends(get_app_session)) -> User:
    """401 for a missing or bad token, 403 for an account that is not active.

    The role and status come from the database on every request, not from the token, so a
    deactivation or a role change takes effect immediately.
    """
    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        raise HTTPException(status_code=401, detail="Not signed in.")
    try:
        payload = decode_access_token(token)
        user_id = int(payload["sub"])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Session expired.") from None
    except (jwt.InvalidTokenError, ValueError):
        raise HTTPException(status_code=401, detail="Not signed in.") from None

    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Not signed in.")
    if user.status != "active":
        raise HTTPException(status_code=403, detail="This account is not active.")
    return user


def require_role(*roles: str) -> Callable[..., User]:
    def dependency(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="You do not have access to this resource.")
        return user

    return dependency


require_analyst = require_role("analyst", "reviewer", "admin")  # not used yet
require_reviewer = require_role("reviewer", "admin")  # not used yet
require_admin = require_role("admin")
