"""Fixtures for tests that run against a real PostgreSQL server.

The tests need the Compose database (or any PostgreSQL 16) and the credentials in .env. If the server
cannot be reached the whole package is skipped, so the rest of the suite still runs. Set
REQUIRE_DB_TESTS=1 (for example in CI) to turn that skip into a failure.

The session fixture below is idempotent: it provisions roles and databases, runs
``alembic upgrade head`` and loads the CSVs, so a fresh database works with a single ``pytest``.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from alembic import command
from alembic.config import Config

from app.core.config import BACKEND_DIR, Settings, get_settings
from app.database.connection import get_analytics_owner_engine
from app.database.loader import DEFAULT_CSV_DIR, load
from app.database.provision import provision

ALEMBIC_INI = BACKEND_DIR / "alembic.ini"
DATA_DIR = BACKEND_DIR / "data"


def _fail_or_skip(reason: str) -> None:
    if os.environ.get("REQUIRE_DB_TESTS") == "1":
        pytest.fail(reason)
    pytest.skip(reason)


@pytest.fixture(scope="session")
def settings() -> Settings:
    return get_settings()


@pytest.fixture(scope="session")
def analytics_ready(settings: Settings) -> Settings:
    """Roles, databases, schema and data are in place."""
    try:
        provision(settings)
    except (psycopg.OperationalError, RuntimeError) as error:
        _fail_or_skip(f"PostgreSQL is not reachable or not configured: {error}")
    command.upgrade(Config(str(ALEMBIC_INI)), "head")
    if not DEFAULT_CSV_DIR.exists():
        _fail_or_skip("Sample CSVs are missing. Run backend/data/generate_data.py first.")
    load(get_analytics_owner_engine())
    return settings


@pytest.fixture(scope="session")
def csv_dir() -> Path:
    return DEFAULT_CSV_DIR


def connect(settings: Settings, user: str, password: str, database: str, **kwargs) -> psycopg.Connection:
    return psycopg.connect(
        host=settings.postgres_host,
        port=settings.postgres_port,
        user=user,
        password=password,
        dbname=database,
        **kwargs,
    )


@pytest.fixture
def admin(analytics_ready: Settings) -> Iterator[psycopg.Connection]:
    url = analytics_ready.admin_url()
    with connect(analytics_ready, url.username, url.password, "postgres", autocommit=True) as connection:
        yield connection


@pytest.fixture
def reader(analytics_ready: Settings) -> Iterator[psycopg.Connection]:
    """A plain connection as the read-only role, with the role's own default settings."""
    s = analytics_ready
    with connect(
        s,
        s.analytics_reader_user,
        s.analytics_reader_password.get_secret_value(),
        s.analytics_db_name,
        autocommit=True,
    ) as connection:
        yield connection


@pytest.fixture
def owner(analytics_ready: Settings) -> Iterator[psycopg.Connection]:
    s = analytics_ready
    with connect(
        s,
        s.analytics_owner_user,
        s.analytics_owner_password.get_secret_value(),
        s.analytics_db_name,
        autocommit=True,
    ) as connection:
        yield connection
