"""Fixtures shared by the API and service tests (auth, query, approvals, audit).

These tests run against real PostgreSQL, in a throwaway database named ``querypilot_auth_test`` that is
created and migrated once for the test session and dropped afterwards. The real ``querypilot`` database
is never touched, so tests can empty tables freely.

If PostgreSQL is not reachable these tests are skipped (REQUIRE_DB_TESTS=1 turns that into a failure).
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable, Iterator

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from pydantic import SecretStr
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.api.rate_limit import limiter
from app.auth.hashing import hash_password
from app.core.config import BACKEND_DIR, Settings, settings as app_settings
from app.database.connection import get_app_session
from app.database.provision import provision
from app.main import app
from app.models.app import User
from tests.db.conftest import _fail_or_skip, connect
from tests.fakes import FakeAgent

SCRATCH_DB = "querypilot_auth_test"
PASSWORD = "Correct-horse-9"
TEST_SECRET = "test-secret-" + "k" * 40


@pytest.fixture
def auth_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """A signing key, development mode, and no rate limiting unless a test turns it on."""
    monkeypatch.setattr(app_settings, "secret_key", SecretStr(TEST_SECRET))
    monkeypatch.setattr(app_settings, "app_env", "development")
    limiter.enabled = False
    limiter.reset()
    yield
    limiter.enabled = False


@pytest.fixture(scope="session")
def password_hash() -> str:
    return hash_password(PASSWORD)  # hashed once: Argon2 is deliberately slow


@pytest.fixture(scope="session")
def scratch_engine() -> Iterator[Engine]:
    s: Settings = app_settings
    try:
        provision(s)
        owner_url = s.analytics_owner_url.set(database=SCRATCH_DB)
        admin_url = s.admin_url()
        with connect(s, admin_url.username, admin_url.password, "postgres", autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(SCRATCH_DB)))
            admin.execute(
                sql.SQL("CREATE DATABASE {} OWNER {}").format(sql.Identifier(SCRATCH_DB), sql.Identifier(s.analytics_owner_user))
            )
    except (psycopg.OperationalError, RuntimeError) as error:
        _fail_or_skip(f"PostgreSQL is not reachable or not configured: {error}")

    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "app_alembic.ini", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env={**os.environ, "APP_DB_NAME": SCRATCH_DB, "DATABASE_URL": ""},
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr

    engine = create_engine(owner_url, pool_pre_ping=True, connect_args={"options": "-c timezone=UTC"})
    yield engine
    engine.dispose()
    with connect(s, admin_url.username, admin_url.password, "postgres", autocommit=True) as admin:
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(SCRATCH_DB)))


@pytest.fixture(scope="session")
def session_factory(scratch_engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=scratch_engine, autoflush=False, expire_on_commit=False)


@pytest.fixture
def db(session_factory: sessionmaker[Session], scratch_engine: Engine) -> Iterator[Session]:
    """A session for arranging and checking data. Every table is emptied after each test."""
    with session_factory() as session:
        yield session
    with scratch_engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE query_attempts, query_approvals, query_runs, audit_logs, refresh_tokens, users RESTART IDENTITY CASCADE"
            )
        )


@pytest.fixture
def new_client(
    session_factory: sessionmaker[Session], db: Session, auth_settings: None
) -> Iterator[Callable[[], TestClient]]:
    """Make API clients (each with its own cookie jar) that talk to the scratch database."""

    def override() -> Iterator[Session]:
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_app_session] = override
    clients: list[TestClient] = []

    def make() -> TestClient:
        client = TestClient(app, base_url="https://testserver")
        clients.append(client)
        return client

    yield make
    for client in clients:
        client.close()
    app.dependency_overrides.pop(get_app_session, None)


@pytest.fixture
def client(new_client: Callable[[], TestClient]) -> TestClient:
    return new_client()


@pytest.fixture
def make_user(db: Session, password_hash: str) -> Callable[..., User]:
    """Create an account directly in the database (not through the API)."""
    counter = iter(range(1, 10_000))

    def make(
        email: str | None = None,
        role: str | None = "analyst",
        status: str = "active",
        name: str | None = None,
        **extra,
    ) -> User:
        n = next(counter)
        user = User(
            name=name or f"User {n}",
            email=email or f"user{n}@example.com",
            password_hash=password_hash,
            role=role if status != "pending" and status != "rejected" else None,
            status=status,
            reason="Needs access for testing.",
            **extra,
        )
        db.add(user)
        db.commit()
        return user

    return make


def login(client: TestClient, email: str, password: str = PASSWORD):
    return client.post("/auth/login", json={"email": email, "password": password})


@pytest.fixture
def fake_agent(monkeypatch: pytest.MonkeyPatch, session_factory: sessionmaker[Session], db: Session) -> FakeAgent:
    """The query service uses a keyword-driven fake agent and the scratch database."""
    from app.services import query_service

    agent = FakeAgent()
    monkeypatch.setattr(query_service, "get_agent", lambda: agent)
    monkeypatch.setattr(query_service, "get_app_sessionmaker", lambda: session_factory)
    return agent


@pytest.fixture
def signed_in(new_client: Callable[[], TestClient], make_user: Callable[..., User]) -> Callable[..., TestClient]:
    """signed_in('reviewer', name='Rita') -> a client already signed in as a new user of that role."""

    def make(role: str = "analyst", **extra) -> TestClient:
        user = make_user(role=role, **extra)
        client = new_client()
        assert login(client, user.email).status_code == 200
        client.user = user  # type: ignore[attr-defined]
        return client

    return make
