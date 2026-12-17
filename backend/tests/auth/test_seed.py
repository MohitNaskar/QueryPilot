"""python -m app.auth.seed: create the first admin."""

from __future__ import annotations

import subprocess
import sys

import pytest
from pydantic import SecretStr
from sqlalchemy import func, select

from app.auth import seed
from app.auth.hashing import verify_password
from app.core.config import BACKEND_DIR, Settings, settings as app_settings
from app.models.app import User

PASSWORD = "Seed-password-1"


def seed_settings(**overrides) -> Settings:
    values = {
        "seed_admin_name": "First Admin",
        "seed_admin_email": "First.Admin@Example.com",
        "seed_admin_password": SecretStr(PASSWORD),
    }
    return app_settings.model_copy(update={**values, **overrides})


def user_count(db) -> int:
    db.expire_all()
    return db.scalar(select(func.count()).select_from(User))


def test_creates_an_active_admin_when_no_users_exist(db, session_factory) -> None:
    code, message = seed.seed_admin(seed_settings(), session_factory)
    assert (code, message) == (0, "Admin created: first.admin@example.com")
    user = db.scalars(select(User)).one()
    assert (user.name, user.email, user.role, user.status) == ("First Admin", "first.admin@example.com", "admin", "active")
    assert user.password_hash.startswith("$argon2id$") and verify_password(PASSWORD, user.password_hash)
    assert PASSWORD not in message and user.password_hash not in message


def test_is_idempotent(db, session_factory) -> None:
    assert seed.seed_admin(seed_settings(), session_factory)[0] == 0
    first_hash = db.scalars(select(User)).one().password_hash
    code, message = seed.seed_admin(seed_settings(seed_admin_password=SecretStr("Another-password-2")), session_factory)
    assert (code, message) == (0, "Admin already exists.")
    assert user_count(db) == 1
    db.expire_all()
    assert db.scalars(select(User)).one().password_hash == first_hash  # an existing account is never changed


@pytest.mark.parametrize(
    "missing,override",
    [
        ("SEED_ADMIN_NAME", {"seed_admin_name": ""}),
        ("SEED_ADMIN_EMAIL", {"seed_admin_email": ""}),
        ("SEED_ADMIN_PASSWORD", {"seed_admin_password": SecretStr("")}),
    ],
)
def test_missing_settings_fail_with_exit_code_1(db, session_factory, missing, override) -> None:
    code, message = seed.seed_admin(seed_settings(**override), session_factory)
    assert code == 1 and missing in message
    assert user_count(db) == 0


def test_weak_password_or_bad_email_fail(db, session_factory) -> None:
    assert seed.seed_admin(seed_settings(seed_admin_password=SecretStr("short")), session_factory)[0] == 1
    assert seed.seed_admin(seed_settings(seed_admin_email="nope"), session_factory)[0] == 1
    assert user_count(db) == 0


def test_main_exits_1_and_prints_no_secret_when_variables_are_missing() -> None:
    """The real command, in a clean environment (no .env values, no database needed)."""
    result = subprocess.run(
        [sys.executable, "-m", "app.auth.seed"],
        cwd=BACKEND_DIR,
        env={
            "PATH": "/usr/bin:/bin",
            "APP_ENV": "development",
            # Blank values override any real .env, so this test can never touch a real database.
            "SEED_ADMIN_NAME": "",
            "SEED_ADMIN_EMAIL": "",
            "SEED_ADMIN_PASSWORD": "",
        },
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 1
    assert "SEED_ADMIN_NAME" in result.stderr and "SEED_ADMIN_EMAIL" in result.stderr and "SEED_ADMIN_PASSWORD" in result.stderr
    assert "Traceback" not in result.stderr


def test_main_reports_an_unconfigured_database_cleanly() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "app.auth.seed"],
        cwd=BACKEND_DIR,
        env={
            "PATH": "/usr/bin:/bin",
            "APP_ENV": "development",
            "SEED_ADMIN_NAME": "First Admin",
            "SEED_ADMIN_EMAIL": "first@example.com",
            "SEED_ADMIN_PASSWORD": PASSWORD,
            "DATABASE_URL": "",
            "ANALYTICS_OWNER_PASSWORD": "",
        },
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 1
    assert "Cannot reach the application database" in result.stderr
    assert "Traceback" not in result.stderr and PASSWORD not in result.stdout + result.stderr
