"""The agent against real PostgreSQL as the read-only role, with a scripted model (no Gemini key needed).

Needs the Compose database (same skip guard as tests/db). These tests check what mocks cannot: that the
per-transaction settings really apply and really end, and that the whole graph works with the real
validator and the real engine on the reference questions.
"""

from __future__ import annotations

import time

import pytest
import sqlalchemy as sa

from ai.agent.graph import create_agent
from ai.agent.nodes import make_execute_sql_node
from ai.agent.state import initial_state
from app.database.connection import get_analytics_reader_engine
from app.security import validate
from tests.agent.conftest import FakeEngine
from tests.db.test_reference_queries import EXPECTED, QUERIES, full_sql

ATTEMPT = {"sql": "x", "rewritten_sql": None, "validation_errors": [], "execution_error": None}


def approved(sql: str) -> dict:
    """A validation result as the validator would produce it. Some tests build one by hand to push SQL
    the validator would refuse straight at the database."""
    return {"valid": True, "sql": sql, "errors": [], "warnings": [], "sensitive_columns": [], "needs_approval": False, "cost_estimate": None}


def execute(sql: str, **options) -> dict:
    node = make_execute_sql_node(get_analytics_reader_engine(), **options)
    state = initial_state("q", "run", 1)
    state.update(attempts=[dict(ATTEMPT)], retry_count=1, validation_result=approved(sql))
    return node(state)


def test_a_real_query_returns_typed_columns_and_rows(analytics_ready) -> None:
    update = execute("SELECT country, COUNT(*) AS customers, ROUND(AVG(id), 2) AS avg_id FROM customers GROUP BY country ORDER BY 1 LIMIT 1000")
    assert [(c["key"], c["kind"]) for c in update["columns"]] == [("country", "text"), ("customers", "integer"), ("avg_id", "currency")]
    assert len(update["rows"]) == 12 and sum(r["customers"] for r in update["rows"]) == 2000
    assert isinstance(update["rows"][0]["avg_id"], float)


def test_timestamps_and_dates_become_text(analytics_ready) -> None:
    update = execute("SELECT created_at, created_at::date AS day FROM customers ORDER BY id LIMIT 1")
    row = update["rows"][0]
    assert isinstance(row["created_at"], str) and row["created_at"].startswith("2025-01-01")
    assert row["day"] == "2025-01-01"


def test_the_query_is_read_only_even_if_the_validator_was_bypassed(analytics_ready) -> None:
    for statement in (
        "DELETE FROM customers WHERE id = -1",
        "UPDATE customers SET country = 'x' WHERE id = -1",
        "INSERT INTO categories (name) VALUES ('Hacked')",
    ):
        update = execute(statement)
        assert update["attempts"][-1]["execution_error"], statement
        assert "rows" not in update
    assert execute("SELECT COUNT(*) AS n FROM categories")["rows"] == [{"n": 10}]


def test_a_slow_query_times_out_and_the_setting_ends_with_the_transaction(analytics_ready) -> None:
    started = time.monotonic()
    update = execute("SELECT pg_sleep(30)", statement_timeout="2s")  # pg_sleep: the validator would refuse it
    assert update["status"] == "timed_out" and update["error"]["title"] == "The query timed out"
    assert 1.5 < time.monotonic() - started < 6

    # The pooled connection is reused. A leaked SET would still show 2s; the role default is 10s.
    with get_analytics_reader_engine().connect() as connection:
        assert connection.execute(sa.text("SHOW statement_timeout")).scalar_one() == "10s"


def test_the_row_cap_applies_even_without_the_validators_limit(analytics_ready) -> None:
    update = execute("SELECT id FROM orders ORDER BY id", max_rows=250)  # no LIMIT in the SQL
    assert len(update["rows"]) == 250


def test_sql_with_colons_and_percent_signs_runs(analytics_ready) -> None:
    update = execute("SELECT '10:30' AS t, 7 % 4 AS m, 5::text AS cast_ LIMIT 1")
    assert update["rows"] == [{"t": "10:30", "m": 3, "cast_": "5"}]


# --------------------------------------------------------------------------- the whole graph


@pytest.fixture
def scripted(mock_llm, schema_info):
    def make(sql: str):
        mock_llm.sql_replies = [f"```sql\n{sql}\n```"]
        return create_agent(llm=mock_llm, validator=validate, engine=get_analytics_reader_engine(), schema=schema_info)

    return make


def run(agent, question="A question?"):
    return agent.invoke(initial_state(question, "run-1", 1))


def test_the_graph_answers_with_the_real_validator_and_database(analytics_ready, scripted) -> None:
    state = run(scripted("SELECT country, COUNT(*) AS n FROM customers GROUP BY country ORDER BY n DESC"))
    assert state["status"] == "success" and len(state["rows"]) == 12
    assert state["chart_spec"]["kind"] == "bar" and state["finding"]
    assert state["attempts"][0]["rewritten_sql"].endswith("LIMIT 1000")


def test_the_graph_caps_an_unbounded_query_at_a_thousand_rows(analytics_ready, scripted) -> None:
    state = run(scripted("SELECT id FROM orders"))
    assert state["status"] == "success" and len(state["rows"]) == 1000


@pytest.mark.parametrize("number", [1, 2, 3, 5, 7, 9, 13])
def test_reference_questions_run_through_the_whole_graph(analytics_ready, scripted, number) -> None:
    expected = EXPECTED[number - 1]
    state = run(scripted(full_sql(QUERIES[number - 1])), expected["question"])
    assert state["status"] == "success", (state["status"], state["error"])
    first = state["rows"][0]
    expected_first = expected["rows"][0]
    for column, value in zip(expected["columns"], expected_first):
        actual = first[column["name"]]
        if column["kind"] == "text":
            assert actual == value
        elif column["kind"] == "int":
            assert actual == int(value)
        else:
            scale = 100 if column["kind"] == "ratio" else 1  # fractions are shown in percent units
            assert actual == pytest.approx(float(value) * scale, rel=1e-3, abs=0.01)


def test_reference_question_one_is_a_percent_column(analytics_ready, scripted) -> None:
    state = run(scripted(full_sql(QUERIES[0])), EXPECTED[0]["question"])
    growth = next(c for c in state["columns"] if c["key"] == "growth")
    assert growth["kind"] == "percent" and state["rows"][0]["growth"] == pytest.approx(57.58, abs=0.01)


@pytest.mark.parametrize("number,column", [(4, "customers.full_name"), (15, "products.cost_price")])
def test_sensitive_reference_questions_wait_for_approval(analytics_ready, scripted, number, column) -> None:
    state = run(scripted(full_sql(QUERIES[number - 1])), EXPECTED[number - 1]["question"])
    assert state["status"] == "awaiting_approval"
    assert column in state["validation_result"]["sensitive_columns"]
    assert state["rows"] is None  # nothing was read


def test_a_blocked_question_never_reaches_the_database(analytics_ready, mock_llm, schema_info) -> None:
    spy = FakeEngine()
    mock_llm.sql_replies = ["```sql\nDELETE FROM customers\n```"]
    agent = create_agent(llm=mock_llm, validator=validate, engine=spy, schema=schema_info)
    state = run(agent, "Delete all customers")
    assert state["status"] == "blocked" and spy.statements == []
    with get_analytics_reader_engine().connect() as connection:
        assert connection.execute(sa.text("SELECT COUNT(*) FROM customers")).scalar_one() == 2000
