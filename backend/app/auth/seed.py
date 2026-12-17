"""Create the first administrator.

    python -m app.auth.seed          (from backend/, virtual environment active)

Reads SEED_ADMIN_NAME, SEED_ADMIN_EMAIL and SEED_ADMIN_PASSWORD from the settings. Safe to run again:
an existing account with that email is left untouched. The password and its hash are never printed.
"""

from __future__ import annotations

import sys
from collections.abc import Callable

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.auth.hashing import hash_password
from app.core.config import Settings, get_settings
from app.models.app import User
from app.schemas.auth import normalise_email, validate_new_password
from app.services import user_service

SessionFactory = Callable[[], Session]


def seed_admin(settings: Settings, session_factory: SessionFactory) -> tuple[int, str]:
    """Return (exit code, message). 0 for created or already present, 1 for a configuration error."""
    name = settings.seed_admin_name.strip()
    email = settings.seed_admin_email.strip()
    password = settings.seed_admin_password.get_secret_value()
    missing = [
        env
        for env, value in (
            ("SEED_ADMIN_NAME", name),
            ("SEED_ADMIN_EMAIL", email),
            ("SEED_ADMIN_PASSWORD", password),
        )
        if not value
    ]
    if missing:
        return 1, f"Cannot create the admin: set {', '.join(missing)}."

    try:
        email = normalise_email(email)
        validate_new_password(password)
    except (ValueError, ValidationError) as error:
        return 1, f"Cannot create the admin: {error}"

    with session_factory() as db:
        if user_service.get_user_by_email(db, email) is not None:
            return 0, "Admin already exists."
        db.add(
            User(
                name=name,
                email=email,
                password_hash=hash_password(password),
                role="admin",
                status="active",
                reason="First administrator (created by the seed script).",
            )
        )
        db.commit()
    return 0, f"Admin created: {email}"


def main() -> int:
    import psycopg
    from sqlalchemy.exc import SQLAlchemyError

    from app.database.connection import get_app_sessionmaker

    # The session is only created after the seed variables have been checked.
    try:
        code, message = seed_admin(get_settings(), lambda: get_app_sessionmaker()())
    except (RuntimeError, SQLAlchemyError, psycopg.Error) as error:
        reason = str(getattr(error, "orig", error)).splitlines()[0] if str(error) else type(error).__name__
        code, message = 1, f"Cannot reach the application database: {reason}"
    print(message, file=sys.stderr if code else sys.stdout)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
