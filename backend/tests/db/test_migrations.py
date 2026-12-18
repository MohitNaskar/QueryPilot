"""Alembic upgrade/downgrade on a scratch database, and idempotent provisioning."""

from __future__ import annotations

import os
import subprocess
import sys

import psycopg
import pytest
from psycopg import sql

from app.core.config import BACKEND_DIR
from app.database.provision import ANALYTICS_TABLES, provision
from tests.db.conftest import connect

SCRATCH_DB = "shop_analytics_migration_test"


def alembic(*args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "ANALYTICS_DB_NAME": SCRATCH_DB}
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


@pytest.fixture
def scratch_database(analytics_ready, admin: psycopg.Connection):
    owner = analytics_ready.analytics_owner_user
    admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(SCRATCH_DB)))
    admin.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(sql.Identifier(SCRATCH_DB), sql.Identifier(owner)))
    yield SCRATCH_DB
    admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(SCRATCH_DB)))


def tables_in(analytics_ready, database: str) -> set[str]:
    s = analytics_ready
    with connect(s, s.analytics_owner_user, s.analytics_owner_password.get_secret_value(), database) as connection:
        rows = connection.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'").fetchall()
    return {r[0] for r in rows}


def test_upgrade_downgrade_upgrade(analytics_ready, scratch_database) -> None:
    result = alembic("upgrade", "head")
    assert result.returncode == 0, result.stderr
    assert tables_in(analytics_ready, scratch_database) == set(ANALYTICS_TABLES) | {"alembic_version"}

    result = alembic("downgrade", "base")
    assert result.returncode == 0, result.stderr
    assert tables_in(analytics_ready, scratch_database) == {"alembic_version"}

    result = alembic("upgrade", "head")
    assert result.returncode == 0, result.stderr
    assert tables_in(analytics_ready, scratch_database) == set(ANALYTICS_TABLES) | {"alembic_version"}


def test_models_and_migration_agree(analytics_ready, scratch_database) -> None:
    assert alembic("upgrade", "head").returncode == 0
    result = alembic("check")
    assert result.returncode == 0, result.stdout + result.stderr


def test_migration_grants_select_to_the_reader(analytics_ready, scratch_database) -> None:
    assert alembic("upgrade", "head").returncode == 0
    s = analytics_ready
    with connect(s, s.analytics_owner_user, s.analytics_owner_password.get_secret_value(), scratch_database) as connection:
        for table in ANALYTICS_TABLES:
            assert connection.execute(
                "SELECT has_table_privilege(%s, %s, 'SELECT')", (s.analytics_reader_user, f"public.{table}")
            ).fetchone()[0]
        assert not connection.execute(
            "SELECT has_table_privilege(%s, 'public.alembic_version', 'SELECT')", (s.analytics_reader_user,)
        ).fetchone()[0]


def test_provisioning_is_safe_to_repeat(analytics_ready, admin: psycopg.Connection) -> None:
    def state():
        roles = admin.execute(
            "SELECT oid, rolname, rolpassword IS NOT NULL FROM pg_roles WHERE rolname LIKE 'querypilot_%' ORDER BY rolname"
        ).fetchall()
        databases = admin.execute(
            "SELECT oid, datname FROM pg_database WHERE datname IN (%s, %s) ORDER BY datname",
            (analytics_ready.analytics_db_name, analytics_ready.app_db_name),
        ).fetchall()
        return [r[0] for r in roles], [d for d in databases]

    before = state()
    granted = provision(analytics_ready)
    provision(analytics_ready)
    assert state() == before  # same roles and databases, none recreated
    assert set(granted) == set(ANALYTICS_TABLES)
    assert len(before[1]) == 2


def test_app_database_holds_only_application_tables(analytics_ready) -> None:
    """The querypilot database holds only application tables (users, tokens, audit, query runs) and no company data."""
    s = analytics_ready
    with connect(s, s.analytics_owner_user, s.analytics_owner_password.get_secret_value(), s.app_db_name) as connection:
        tables = {r[0] for r in connection.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'").fetchall()}
    app_tables = {"users", "refresh_tokens", "audit_logs", "query_runs", "query_attempts", "query_approvals", "alembic_version"}
    assert tables <= app_tables
    assert not tables & set(ANALYTICS_TABLES)
