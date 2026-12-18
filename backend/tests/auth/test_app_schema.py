"""The application database schema: migration up and down, constraints, and no access for the reader."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest
from psycopg import errors, sql

from app.core.config import BACKEND_DIR
from tests.db.conftest import connect

APP_TABLES = {"users", "refresh_tokens", "audit_logs", "query_runs", "query_attempts", "query_approvals"}
MIGRATION_DB = "querypilot_migration_test"


def alembic(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "app_alembic.ini", *args],
        cwd=BACKEND_DIR,
        env={**os.environ, "APP_DB_NAME": MIGRATION_DB, "DATABASE_URL": ""},
        capture_output=True,
        text=True,
        timeout=120,
    )


@pytest.fixture
def migration_db(scratch_engine):
    from app.core.config import settings as s

    admin_url = s.admin_url()
    with connect(s, admin_url.username, admin_url.password, "postgres", autocommit=True) as admin:
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(MIGRATION_DB)))
        admin.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(sql.Identifier(MIGRATION_DB), sql.Identifier(s.analytics_owner_user)))
        yield s
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(MIGRATION_DB)))


def tables(s) -> set[str]:
    with connect(s, s.analytics_owner_user, s.analytics_owner_password.get_secret_value(), MIGRATION_DB) as c:
        return {r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'").fetchall()}


def test_upgrade_downgrade_upgrade_and_no_drift(migration_db) -> None:
    assert alembic("upgrade", "head").returncode == 0
    assert tables(migration_db) == APP_TABLES | {"alembic_version"}
    assert alembic("check").returncode == 0  # the models and the migration agree

    assert alembic("downgrade", "base").returncode == 0
    assert tables(migration_db) == {"alembic_version"}
    assert alembic("upgrade", "head").returncode == 0
    assert tables(migration_db) == APP_TABLES | {"alembic_version"}


def test_the_reader_role_has_no_access_to_the_app_tables(migration_db) -> None:
    s = migration_db
    assert alembic("upgrade", "head").returncode == 0
    with connect(s, s.analytics_owner_user, s.analytics_owner_password.get_secret_value(), MIGRATION_DB) as c:
        for table in APP_TABLES:
            for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                assert not c.execute(
                    "SELECT has_table_privilege(%s, %s, %s)", (s.analytics_reader_user, f"public.{table}", privilege)
                ).fetchone()[0], (table, privilege)
    # Connecting to the real querypilot database is refused: see tests/db/test_reader_permissions.py.


# --------------------------------------------------------------------------- constraints


@pytest.fixture
def conn(scratch_engine, db):
    from app.core.config import settings as s

    with connect(s, s.analytics_owner_user, s.analytics_owner_password.get_secret_value(), "querypilot_auth_test") as c:
        yield c
        c.rollback()


def insert_user(c, email="x@example.com", role="analyst", status="active", name="X") -> None:
    c.execute(
        "INSERT INTO users (name, email, password_hash, role, status, reason) VALUES (%s, %s, 'h', %s, %s, 'because')",
        (name, email, role, status),
    )


@pytest.mark.parametrize(
    "kwargs,error",
    [
        ({"role": "superuser"}, errors.CheckViolation),
        ({"status": "banned"}, errors.CheckViolation),
        ({"role": None, "status": "active"}, errors.CheckViolation),  # an active account must have a role
    ],
)
def test_user_check_constraints(conn, kwargs, error) -> None:
    with pytest.raises(error):
        insert_user(conn, **kwargs)


def test_pending_user_may_have_no_role_and_defaults_apply(conn) -> None:
    conn.execute("INSERT INTO users (name, email, password_hash, reason) VALUES ('P', 'p@example.com', 'h', 'because')")
    row = conn.execute("SELECT role, status, created_at IS NOT NULL, updated_at IS NOT NULL FROM users").fetchone()
    assert row == (None, "pending", True, True)


def test_email_is_unique(conn) -> None:
    insert_user(conn, email="same@example.com")
    with pytest.raises(errors.UniqueViolation):
        insert_user(conn, email="same@example.com")


def test_refresh_tokens_are_deleted_with_their_user_but_audit_entries_are_not(conn) -> None:
    insert_user(conn, email="u@example.com")
    uid = conn.execute("SELECT id FROM users").fetchone()[0]
    conn.execute("INSERT INTO refresh_tokens (user_id, token_hash, expires_at) VALUES (%s, 'abc', now())", (uid,))
    conn.execute("INSERT INTO audit_logs (user_id, user_name, action) VALUES (%s, 'X', 'account.signup')", (uid,))
    with pytest.raises(errors.UniqueViolation):
        conn.execute("INSERT INTO refresh_tokens (user_id, token_hash, expires_at) VALUES (%s, 'abc', now())", (uid,))
    conn.rollback()
    insert_user(conn, email="u@example.com")
    uid = conn.execute("SELECT id FROM users").fetchone()[0]
    conn.execute("INSERT INTO refresh_tokens (user_id, token_hash, expires_at) VALUES (%s, 'abc', now())", (uid,))
    conn.execute("DELETE FROM users WHERE id = %s", (uid,))
    assert conn.execute("SELECT count(*) FROM refresh_tokens").fetchone()[0] == 0

    insert_user(conn, email="v@example.com")
    vid = conn.execute("SELECT id FROM users").fetchone()[0]
    conn.execute("INSERT INTO audit_logs (user_id, user_name, action) VALUES (%s, 'V', 'account.signup')", (vid,))
    with pytest.raises(errors.ForeignKeyViolation):  # audit history blocks deleting the account
        conn.execute("DELETE FROM users WHERE id = %s", (vid,))
