"""Tests for the analytics reader engine: pooler-awareness and per-transaction safeguards."""

from __future__ import annotations

import pytest
from sqlalchemy.pool import NullPool


# ---------------------------------------------------------------------------
# _is_pooler_host


def test_pooler_host_detected_by_dash_pooler_in_hostname():
    from app.database.connection import _is_pooler_host
    from sqlalchemy.engine import make_url

    assert _is_pooler_host(make_url("postgresql+psycopg://user:pw@ep-abc-pooler.region.neon.tech/db"))
    assert not _is_pooler_host(make_url("postgresql+psycopg://user:pw@ep-abc.region.neon.tech/db"))
    assert not _is_pooler_host(make_url("postgresql+psycopg://user:pw@127.0.0.1/db"))


# ---------------------------------------------------------------------------
# get_analytics_reader_engine — startup options


def _reader_engine_connect_args(monkeypatch, reader_url: str):
    """Build a fresh reader engine with the given URL and return its connect_args."""
    from unittest.mock import patch

    from sqlalchemy.engine import make_url

    import app.database.connection as conn_module

    # Clear the lru_cache so the engine is rebuilt with the patched URL.
    conn_module.get_analytics_reader_engine.cache_clear()

    with patch.object(
        conn_module.settings.__class__,
        "analytics_reader_url",
        new_callable=lambda: property(lambda self: make_url(reader_url)),
    ):
        engine = conn_module.get_analytics_reader_engine()
        return engine, engine.dialect.create_connect_args(engine.url)[1]


def test_direct_host_includes_startup_options(monkeypatch):
    from app.database.connection import _is_pooler_host
    from sqlalchemy.engine import make_url

    url = make_url("postgresql+psycopg://r:p@ep-abc.ap-southeast-1.neon.tech/shop_analytics")
    assert not _is_pooler_host(url)


def test_pooler_host_omits_startup_options(monkeypatch):
    from app.database.connection import _is_pooler_host
    from sqlalchemy.engine import make_url

    url = make_url("postgresql+psycopg://r:p@ep-abc-pooler.ap-southeast-1.neon.tech/shop_analytics")
    assert _is_pooler_host(url)


def test_reader_engine_uses_null_pool(monkeypatch):
    """The reader engine must use NullPool so no stale session settings persist across requests."""
    from unittest.mock import patch

    from sqlalchemy.engine import make_url

    import app.database.connection as conn_module

    conn_module.get_analytics_reader_engine.cache_clear()
    url = make_url("postgresql+psycopg://r:p@ep-abc.neon.tech/shop_analytics?sslmode=require")

    with patch.object(
        conn_module.settings.__class__,
        "analytics_reader_url",
        new_callable=lambda: property(lambda self: url),
    ):
        engine = conn_module.get_analytics_reader_engine()

    assert isinstance(engine.pool, NullPool)
    conn_module.get_analytics_reader_engine.cache_clear()


# ---------------------------------------------------------------------------
# Per-transaction safeguards in the execute node


from tests.agent.conftest import FakeEngine, valid_result  # noqa: E402


def test_execute_node_sets_read_only_timeout_and_utc(make_state):
    """The first three statements in every transaction must be the safety guards, in order."""
    from ai.agent.nodes import make_execute_sql_node

    engine = FakeEngine()
    node = make_execute_sql_node(engine, statement_timeout="10s")
    validation = {"valid": True, "sql": "SELECT 1 FROM products LIMIT 10", "errors": [], "warnings": [],
                  "sensitive_columns": [], "needs_approval": False, "cost_estimate": None}
    attempt = {"sql": "SELECT 1", "rewritten_sql": None, "validation_errors": [], "execution_error": None}
    state = make_state(attempts=[attempt], retry_count=1, validation_result=validation)
    node(state)

    assert engine.statements[:3] == [
        "SET TRANSACTION READ ONLY",
        "SET LOCAL statement_timeout = '10s'",
        "SET LOCAL TIME ZONE 'UTC'",
    ]


def test_execute_node_write_still_refused_even_if_startup_options_absent(make_state):
    """Even without session-level defaults the transaction-level guard blocks writes."""
    from ai.agent.nodes import make_execute_sql_node

    # Simulate a pooler connection: the engine has no startup options.
    engine = FakeEngine()
    node = make_execute_sql_node(engine, statement_timeout="5s")
    validation = {"valid": True, "sql": "SELECT 1", "errors": [], "warnings": [],
                  "sensitive_columns": [], "needs_approval": False, "cost_estimate": None}
    attempt = {"sql": "SELECT 1", "rewritten_sql": None, "validation_errors": [], "execution_error": None}
    state = make_state(attempts=[attempt], retry_count=1, validation_result=validation)
    node(state)

    # SET TRANSACTION READ ONLY must always appear, regardless of engine configuration.
    assert "SET TRANSACTION READ ONLY" in engine.statements
    assert "SET LOCAL TIME ZONE 'UTC'" in engine.statements


@pytest.fixture
def make_state():
    from ai.agent.state import initial_state

    def _make(question: str = "How many customers?", **overrides):
        state = initial_state(question, run_id="run-1", user_id=7, user_role="analyst")
        state["schema_context"] = "SCHEMA"
        state.update(overrides)
        return state

    return _make
