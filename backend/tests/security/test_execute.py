"""Validated SQL against real PostgreSQL, as the read-only role.

Needs the Compose database (same skip guard as tests/db). Every query is validated first and the
*rewritten* SQL (result.sql) is what runs, exactly as the executor will do.
"""

from __future__ import annotations

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import InternalError, ProgrammingError

from app.database.connection import get_analytics_reader_engine
from app.security import validate
from tests.db.test_reference_queries import EXPECTED, QUERIES, full_sql, normalise


def run_validated(sql: str) -> tuple[list[str], list[tuple]]:
    result = validate(sql)
    assert result.valid, result.errors
    with get_analytics_reader_engine().connect() as connection:
        cursor = connection.execute(sa.text(result.sql))
        return list(cursor.keys()), cursor.fetchall()


@pytest.mark.parametrize("number", range(1, 16))
def test_each_reference_question_validates_and_returns_the_expected_answer(analytics_ready, number: int) -> None:
    expected = EXPECTED[number - 1]
    assert expected["number"] == number

    columns, rows = run_validated(full_sql(QUERIES[number - 1]))

    assert columns == [c["name"] for c in expected["columns"]]
    assert len(rows) <= 1000
    kinds = [c["kind"] for c in expected["columns"]]
    actual = [[normalise(v, k) for v, k in zip(row, kinds)] for row in rows][: len(expected["rows"])]
    wanted = [[normalise(v, k) for v, k in zip(row, kinds)] for row in expected["rows"]]
    assert actual == wanted, expected["question"]


def test_the_injected_limit_really_caps_the_rows_returned(analytics_ready) -> None:
    _, rows = run_validated("SELECT id FROM orders")  # 20,000 rows in the table
    assert len(rows) == 1000


def test_a_reduced_limit_really_caps_the_rows_returned(analytics_ready) -> None:
    _, rows = run_validated("SELECT id FROM orders LIMIT 5000")
    assert len(rows) == 1000


def test_a_limit_in_a_subquery_does_not_unbound_the_outer_query(analytics_ready) -> None:
    """Without the outer LIMIT this joins 20,000 orders to a one-row subquery."""
    _, rows = run_validated(
        "SELECT o.id FROM orders o JOIN (SELECT order_id FROM payments) y ON y.order_id = o.id"
    )
    assert len(rows) == 1000


def test_a_union_is_capped_as_a_whole(analytics_ready) -> None:
    _, rows = run_validated("SELECT id FROM orders UNION ALL SELECT id FROM payments")
    assert len(rows) == 1000


def test_validated_queries_with_comments_and_semicolons_run(analytics_ready) -> None:
    _, rows = run_validated("SELECT COUNT(*) AS n FROM customers /* all of them */ ; ")
    assert rows == [(2000,)]


def test_whole_row_and_count_queries_run(analytics_ready) -> None:
    _, rows = run_validated("SELECT COUNT(DISTINCT country) FROM customers")
    assert rows[0][0] == 12


# --------------------------------------------------------------------------- the second layer


def test_database_refuses_a_write_that_skipped_the_validator(analytics_ready) -> None:
    """Belt and braces: even if the validator missed a statement, the database role refuses it."""
    insert = "INSERT INTO customers (full_name, email, phone, country, created_at) VALUES ('x', 'x@example.com', '1', 'US', now())"
    assert not validate(insert).valid  # the validator would have stopped it first

    # 1. The reader's sessions are read-only by default. SQLAlchemy has begun the transaction already, so
    #    this surfaces as a read-only transaction error (InternalError), not a privilege error.
    with get_analytics_reader_engine().connect() as connection:
        with pytest.raises((ProgrammingError, InternalError)):
            connection.execute(sa.text(insert))

    # 2. With read-only switched off for the session, the missing INSERT privilege stops it:
    #    this is the grant layer, independent of any session setting.
    with get_analytics_reader_engine().connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.exec_driver_sql("SET default_transaction_read_only = off")
        with pytest.raises(ProgrammingError, match="permission denied"):
            connection.execute(sa.text(insert))


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE customers SET country = 'x'",
        "DELETE FROM customers",
        "TRUNCATE customers",
        "DROP TABLE customers",
        "CREATE TEMPORARY TABLE t (id int)",
    ],
)
def test_database_refuses_other_statements_that_skipped_the_validator(analytics_ready, statement: str) -> None:
    assert not validate(statement).valid
    with get_analytics_reader_engine().connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.exec_driver_sql("SET default_transaction_read_only = off")
        with pytest.raises(ProgrammingError, match="permission denied|must be owner"):
            connection.execute(sa.text(statement))


def test_database_refuses_tables_the_validator_would_refuse(analytics_ready) -> None:
    assert not validate("SELECT * FROM pg_authid").valid
    with get_analytics_reader_engine().connect() as connection:
        with pytest.raises(ProgrammingError, match="permission denied"):
            connection.execute(sa.text("SELECT * FROM pg_authid"))


def test_why_set_config_must_be_blocked_by_the_validator(analytics_ready) -> None:
    """The one gap the database role cannot close: a plain SELECT can change the session's own settings.

    Run raw, set_config removes the 10 second timeout and the read-only default for the session, so the
    validator has to refuse it. (Even then writes stay impossible: the grants are the boundary.)
    """
    call = "SELECT set_config('statement_timeout', '0', false)"
    assert not validate(call).valid

    with get_analytics_reader_engine().connect() as connection:
        connection.execute(sa.text(call))
        assert connection.execute(sa.text("SHOW statement_timeout")).scalar_one() == "0"
        connection.execute(sa.text("SELECT set_config('default_transaction_read_only', 'off', false)"))
        connection.rollback()
        connection.execute(sa.text("SELECT 1"))  # a new transaction, now read-write
        with pytest.raises(ProgrammingError, match="permission denied"):
            connection.execute(sa.text("DELETE FROM customers"))  # still refused: the grants hold
