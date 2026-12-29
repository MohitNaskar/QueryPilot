"""Each node in isolation, with the model, validator and database mocked."""

from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage

from ai.agent import nodes
from ai.agent.nodes import (
    awaiting_approval_node,
    blocked_node,
    build_columns_and_rows,
    choose_chart,
    extract_sql,
    failed_node,
    make_build_schema_context_node,
    make_execute_sql_node,
    make_format_result_node,
    make_generate_sql_node,
    make_validate_sql_node,
    put_step,
    short_title,
)
from tests.agent.conftest import (
    DEFAULT_FINDING,
    TODAY,
    FakeEngine,
    db_error,
    invalid_result,
    timeout_error,
    valid_result,
)

ATTEMPT = {"sql": "SELECT 1", "rewritten_sql": None, "validation_errors": [], "execution_error": None}


def attempt(**overrides) -> dict:
    return {**ATTEMPT, **overrides}


# --------------------------------------------------------------------------- build_schema_context_node


def test_schema_context_is_built(schema_info, make_state) -> None:
    node = make_build_schema_context_node(schema_info, today=lambda: TODAY)
    context = node(make_state(schema_context=None))["schema_context"]
    assert isinstance(context, str) and context
    for table in ("customers", "categories", "suppliers", "products", "promotions", "orders", "order_items",
                  "payments", "shipments", "inventory", "returns", "reviews"):  # fmt: skip
        assert f"\n{table} (≈" in context


def test_schema_context_marks_exactly_the_sensitive_columns(schema_info, make_state) -> None:
    context = make_build_schema_context_node(schema_info, today=lambda: TODAY)(make_state(schema_context=None))["schema_context"]
    marked = {line.split()[0] for line in context.splitlines() if "⚠ SENSITIVE" in line and not line.startswith("-")}
    assert marked == {"full_name", "email", "phone", "contact_email", "cost_price"}
    assert "  email" in context and "text" in next(line for line in context.splitlines() if line.strip().startswith("email"))


def test_schema_context_has_the_last_quarter(schema_info, make_state) -> None:
    context = make_build_schema_context_node(schema_info, today=lambda: TODAY)(make_state(schema_context=None))["schema_context"]
    assert "Last quarter: Q3 2026 (Jul 1 – Sep 30 2026)" in context
    assert "Current date: 2026-12-17" in context
    assert "RELATIONSHIPS" in context and "orders.customer_id → customers.id" in context
    assert "orders.promotion_id → promotions.id  (nullable)" in context
    assert "orders.status: pending, processing, shipped, delivered, cancelled" in context  # read from the CHECK constraint


def test_schema_context_node_is_idempotent(schema_info, make_state) -> None:
    node = make_build_schema_context_node(schema_info, today=lambda: TODAY)
    assert node(make_state(schema_context="already built")) == {}


def test_schema_context_describes_only_allowed_tables(schema_info, make_state) -> None:
    from dataclasses import replace

    narrow = replace(schema_info, allowed_tables={"customers"})
    context = make_build_schema_context_node(narrow, today=lambda: TODAY)(make_state(schema_context=None))["schema_context"]
    assert "customers" in context and "\norders (" not in context and "orders.customer_id" not in context


# --------------------------------------------------------------------------- generate_sql_node


def test_extracts_sql_from_a_code_block(mock_llm, make_state) -> None:
    mock_llm.sql_replies = ["Here you go:\n```sql\nSELECT COUNT(*) FROM customers\n```\nHope that helps."]
    update = make_generate_sql_node(mock_llm)(make_state())
    assert update["attempts"][0]["sql"] == "SELECT COUNT(*) FROM customers"


def test_extracts_sql_from_a_code_block_case_insensitively(mock_llm, make_state) -> None:
    mock_llm.sql_replies = ["```SQL\nselect 1\n```"]
    assert make_generate_sql_node(mock_llm)(make_state())["attempts"][0]["sql"] == "select 1"


def test_extracts_plain_select_when_there_is_no_code_block(mock_llm, make_state) -> None:
    mock_llm.sql_replies = ["Sure! SELECT id FROM orders WHERE id > 5"]
    assert make_generate_sql_node(mock_llm)(make_state())["attempts"][0]["sql"] == "SELECT id FROM orders WHERE id > 5"


def test_extracts_a_cte_query_without_a_code_block(mock_llm, make_state) -> None:
    mock_llm.sql_replies = ["WITH a AS (SELECT 1 AS n) SELECT n FROM a"]
    assert make_generate_sql_node(mock_llm)(make_state())["attempts"][0]["sql"].startswith("WITH a AS")


@pytest.mark.parametrize(
    "reply", ["", "I cannot help with that.", "```\nnothing here\n```", "```sql\n```"], ids=["empty", "prose", "plain fence", "empty sql fence"]
)
def test_returns_a_failed_attempt_when_the_model_returns_no_sql(mock_llm, make_state, reply) -> None:
    mock_llm.sql_replies = [reply]
    update = make_generate_sql_node(mock_llm)(make_state())
    assert update["attempts"] == [{"sql": "", "rewritten_sql": None, "validation_errors": ["No SQL found in response."], "execution_error": None}]
    assert update["retry_count"] == 1


def test_model_reply_as_a_list_of_parts(mock_llm, make_state) -> None:
    """Newer Gemini models return content as a list of parts, not a string."""
    mock_llm.invoke.side_effect = lambda messages: AIMessage(content=[{"type": "text", "text": "```sql\nSELECT 2\n```"}])
    assert make_generate_sql_node(mock_llm)(make_state())["attempts"][0]["sql"] == "SELECT 2"


def test_first_attempt_sends_the_question_and_the_schema(mock_llm, make_state) -> None:
    make_generate_sql_node(mock_llm)(make_state("Which category grew fastest?", schema_context="THE SCHEMA"))
    system, human = mock_llm.invoke.call_args.args[0]
    assert "THE SCHEMA" in system.content and "ONLY the SQL query" in system.content
    assert human.content == "Question: Which category grew fastest?"


def test_retry_builds_a_retry_message(mock_llm, make_state) -> None:
    previous = attempt(sql="SELECT * FROM users", validation_errors=["Table 'users' is not in the allow-list."])
    make_generate_sql_node(mock_llm)(make_state("Q?", attempts=[previous], retry_count=1))
    human = mock_llm.invoke.call_args.args[0][1].content
    assert human == (
        "Question: Q?\n\nAttempt 1 failed.\n\nSQL you wrote:\n```sql\nSELECT * FROM users\n```\n\n"
        "Error: Table 'users' is not in the allow-list."
    )


def test_retry_after_a_database_error_uses_the_execution_error(mock_llm, make_state) -> None:
    previous = attempt(sql="SELECT foo", execution_error='column "foo" does not exist')
    make_generate_sql_node(mock_llm)(make_state(attempts=[previous], retry_count=1))
    assert mock_llm.invoke.call_args.args[0][1].content.endswith('Error: column "foo" does not exist')


def test_generate_appends_to_attempts_and_counts(mock_llm, make_state) -> None:
    first = attempt(sql="SELECT 0", validation_errors=["boom"])
    update = make_generate_sql_node(mock_llm)(make_state(attempts=[first], retry_count=1))
    assert [a["sql"] for a in update["attempts"]] == ["SELECT 0", "SELECT 1"]
    assert update["retry_count"] == 2
    assert update["trail"][0]["id"] == "generated" and update["trail"][0]["state"] == "done"


def test_generate_does_not_modify_the_state_it_was_given(mock_llm, make_state) -> None:
    state = make_state()
    make_generate_sql_node(mock_llm)(state)
    assert state["attempts"] == [] and state["retry_count"] == 0 and state["trail"] == []


def test_every_model_failing_is_a_failed_run_not_a_crash(mock_llm, make_state) -> None:
    mock_llm.error = RuntimeError("quota exhausted for key AIza-secret")
    update = make_generate_sql_node(mock_llm)(make_state())
    assert update["status"] == "failed"
    assert update["error"]["title"] == "The language model is unavailable"
    assert "AIza" not in str(update) and "quota" not in str(update)  # the error text is never passed on
    assert update["trail"][0]["state"] == "failed"


# --------------------------------------------------------------------------- validate_sql_node


def test_validate_calls_the_validator_with_the_last_attempts_sql(mock_validator, make_state) -> None:
    attempts = [attempt(sql="SELECT 0"), attempt(sql="SELECT 1")]
    make_validate_sql_node(mock_validator)(make_state(attempts=attempts, retry_count=2))
    mock_validator.assert_called_once_with("SELECT 1")


def test_validate_stores_the_rewritten_sql_when_valid(mock_validator, make_state) -> None:
    mock_validator.side_effect = lambda sql: valid_result(sql + " LIMIT 1000", warnings=["LIMIT 1000 added automatically."])
    update = make_validate_sql_node(mock_validator)(make_state(attempts=[attempt(sql="SELECT 1")], retry_count=1))
    assert update["attempts"][0]["rewritten_sql"] == "SELECT 1 LIMIT 1000"
    assert update["attempts"][0]["validation_errors"] == []
    assert update["validation_result"]["valid"] is True and update["validation_result"]["sql"] == "SELECT 1 LIMIT 1000"


def test_validate_stores_the_errors_when_invalid(mock_validator, make_state) -> None:
    mock_validator.side_effect = lambda sql: invalid_result("Table 'users' is not in the allow-list.", "Another problem.")
    update = make_validate_sql_node(mock_validator)(make_state(attempts=[attempt(sql="SELECT * FROM users")], retry_count=1))
    assert update["attempts"][0]["rewritten_sql"] is None
    assert update["attempts"][0]["validation_errors"] == ["Table 'users' is not in the allow-list.", "Another problem."]
    assert update["validation_result"]["valid"] is False


def test_validate_updates_the_trail(mock_validator, make_state) -> None:
    update = make_validate_sql_node(mock_validator)(make_state(attempts=[attempt()], retry_count=1))
    step = update["trail"][0]
    assert (step["id"], step["state"]) == ("validated", "done")
    assert step["details"][0]["outcome"] == "pass"


def test_a_rejected_attempt_is_recorded_in_the_trail(mock_validator, make_state) -> None:
    mock_validator.side_effect = lambda sql: invalid_result("Function 'pg_sleep' is not allowed.")
    step = make_validate_sql_node(mock_validator)(make_state(attempts=[attempt()], retry_count=1))["trail"][0]
    assert step["state"] == "running"  # a retry may still follow
    assert step["details"] == [{"text": "Attempt 1 rejected: Function 'pg_sleep' is not allowed.", "outcome": "fail"}]


def test_empty_sql_is_not_sent_to_the_validator(mock_validator, make_state) -> None:
    empty = attempt(sql="", validation_errors=["No SQL found in response."])
    update = make_validate_sql_node(mock_validator)(make_state(attempts=[empty], retry_count=1))
    mock_validator.assert_not_called()
    assert update["validation_result"]["errors"] == ["No SQL found in response."]


def test_validate_serialises_a_real_validation_result(make_state) -> None:
    from app.security import validate

    update = make_validate_sql_node(validate)(make_state(attempts=[attempt(sql="SELECT email FROM customers")], retry_count=1))
    result = update["validation_result"]
    assert isinstance(result, dict) and result["needs_approval"] is True
    assert result["sensitive_columns"] == ["customers.email"]
    assert result["cost_estimate"]["rows_scanned"] == 2000


# --------------------------------------------------------------------------- execute_sql_node


def approved(sql: str = "SELECT n FROM t LIMIT 1000", **overrides) -> dict:
    return {"valid": True, "sql": sql, "errors": [], "warnings": [], "sensitive_columns": [], "needs_approval": False,
            "cost_estimate": None, **overrides}  # fmt: skip


def run_execute(make_state, engine, validation=None, **options):
    node = make_execute_sql_node(engine, **options)
    state = make_state(attempts=[attempt()], retry_count=1, validation_result=approved() if validation is None else validation)
    return node(state), state


def test_execute_sets_read_only_and_the_timeout_before_the_query(make_state) -> None:
    engine = FakeEngine()
    run_execute(make_state, engine)
    assert engine.statements == [
        "SET TRANSACTION READ ONLY",
        "SET LOCAL statement_timeout = '10s'",
        "SET LOCAL TIME ZONE 'UTC'",
        "SELECT n FROM t LIMIT 1000",
    ]


def test_execute_runs_the_rewritten_sql_not_the_original(make_state) -> None:
    engine = FakeEngine()
    run_execute(make_state, engine, approved("SELECT n FROM t LIMIT 1000"))
    assert engine.statements[-1] == "SELECT n FROM t LIMIT 1000"  # the attempt's own sql was "SELECT 1"


def test_execute_uses_the_configured_timeout(make_state) -> None:
    engine = FakeEngine()
    run_execute(make_state, engine, statement_timeout="2s")
    assert "SET LOCAL statement_timeout = '2s'" in engine.statements


@pytest.mark.parametrize("bad", ["10", "10; DROP TABLE x", "'10s'", "abc", ""])
def test_a_malformed_timeout_setting_is_refused_at_build_time(bad) -> None:
    with pytest.raises(ValueError):
        make_execute_sql_node(FakeEngine(), statement_timeout=bad)


def test_execute_maps_column_kinds(make_state) -> None:
    from datetime import datetime
    from decimal import Decimal

    engine = FakeEngine(
        names=["category", "orders", "revenue", "growth_rate", "growth_pct", "day"],
        rows=[("Books", 12, Decimal("1234.50"), Decimal("0.5758"), Decimal("12.5"), datetime(2026, 7, 1, 9, 30)),
              ("Toys", 7, Decimal("99.00"), Decimal("-0.12"), Decimal("3.1"), datetime(2026, 7, 2, 0, 0))],
    )  # fmt: skip
    update, _ = run_execute(make_state, engine)
    assert update["columns"] == [
        {"key": "category", "label": "Category", "kind": "text"},
        {"key": "orders", "label": "Orders", "kind": "integer"},
        {"key": "revenue", "label": "Revenue", "kind": "currency"},
        {"key": "growth_rate", "label": "Growth rate", "kind": "percent"},
        {"key": "growth_pct", "label": "Growth pct", "kind": "percent"},
        {"key": "day", "label": "Day", "kind": "text"},
    ]
    assert update["rows"][0] == {"category": "Books", "orders": 12, "revenue": 1234.5, "growth_rate": 57.58,
                                  "growth_pct": 12.5, "day": "2026-07-01 09:30:00"}  # fmt: skip
    assert update["rows"][1]["growth_rate"] == -12.0  # a fraction becomes percent units; *_pct is already percent
    assert update["execution_ms"] >= 0
    assert update["trail"][-1]["state"] == "done" and update["trail"][-1]["id"] == "executed"


def test_duplicate_column_names_get_distinct_keys() -> None:
    columns, rows = build_columns_and_rows(["id", "id", "name"], [(1, 2, "x")])
    assert [c["key"] for c in columns] == ["id", "id_2", "name"]
    assert rows == [{"id": 1, "id_2": 2, "name": "x"}]


def test_a_ratio_named_column_with_big_values_is_already_percent() -> None:
    columns, rows = build_columns_and_rows(["growth"], [(46.8,), (12.0,)])
    assert columns[0]["kind"] == "percent" and rows[0]["growth"] == 46.8


def test_execute_caps_the_rows_it_reads(make_state) -> None:
    engine = FakeEngine(rows=[(i,) for i in range(50)])
    update, _ = run_execute(make_state, engine, max_rows=10)
    assert len(update["rows"]) == 10


def test_execute_returns_timed_out_on_a_timeout(make_state) -> None:
    update, _ = run_execute(make_state, FakeEngine(error=timeout_error()))
    assert update["status"] == "timed_out"
    assert update["error"]["title"] == "The query timed out"
    assert update["trail"][-1]["state"] == "failed"
    assert "attempts" not in update  # a timeout is not a retryable SQL error


def test_execute_stores_other_database_errors_on_the_attempt(make_state) -> None:
    update, _ = run_execute(make_state, FakeEngine(error=db_error('column "foo" does not exist')))
    assert update["attempts"][-1]["execution_error"] == 'column "foo" does not exist'
    assert "status" not in update
    assert update["trail"][-1]["state"] == "running"  # a retry may still follow


def test_execute_refuses_sql_that_was_not_approved(make_state) -> None:
    engine = FakeEngine()
    for bad in (None, {}, approved(valid=False), approved(sql=None), approved(sql="")):
        update, _ = run_execute(make_state, engine, validation=bad if bad is not None else {})
        assert update["attempts"][-1]["execution_error"] == "The query was not approved for execution."
    assert engine.statements == []  # nothing reached the database


def test_unexpected_exceptions_do_not_crash_the_run(make_state) -> None:
    update, _ = run_execute(make_state, FakeEngine(error=RuntimeError("disk on fire /var/secret")))
    assert update["attempts"][-1]["execution_error"] == "Unexpected error while running the query."
    assert "secret" not in str(update)


def test_percent_signs_and_colons_in_sql_are_sent_unchanged(make_state) -> None:
    sql = "SELECT '10:30' AS t, 5 % 2 AS m, x::int FROM t WHERE name LIKE 'a%' LIMIT 10"
    engine = FakeEngine()
    run_execute(make_state, engine, approved(sql))
    assert engine.statements[-1] == sql


# --------------------------------------------------------------------------- format_result_node


def result_state(make_state, columns, rows, **overrides):
    values = {"columns": columns, "rows": rows, "attempts": [attempt()], "retry_count": 1, **overrides}
    return make_state("Which product category had the highest revenue growth over the last quarter?", **values)


def col(key, kind, label=None) -> dict:
    return {"key": key, "label": label or key.title(), "kind": kind}


def test_no_rows_status(mock_llm, make_state) -> None:
    update = make_format_result_node(mock_llm)(result_state(make_state, [col("n", "integer")], []))
    assert update["status"] == "no_rows" and update["finding"] == "The query returned no rows."
    mock_llm.invoke.assert_not_called()  # nothing to summarise, no model call


def test_the_model_writes_the_finding(mock_llm, make_state) -> None:
    rows = [{"category": c, "revenue": 10.0 * i} for i, c in enumerate("ABCDEFG", 1)]
    update = make_format_result_node(mock_llm)(result_state(make_state, [col("category", "text"), col("revenue", "currency")], rows))
    assert update["finding"] == DEFAULT_FINDING
    prompt = mock_llm.invoke.call_args.args[0][0].content
    assert "7 rows with columns: ['category', 'revenue']" in prompt
    assert '"category": "E"' in prompt and '"category": "F"' not in prompt  # only the first five rows
    assert "Do not start with 'The query' or 'The data'" in prompt


def test_the_finding_can_be_written_without_sending_any_rows(mock_llm, make_state) -> None:
    rows = [{"category": "Books", "revenue": 1.0}, {"category": "Toys", "revenue": 2.0}]
    make_format_result_node(mock_llm, finding_sample_rows=0)(result_state(make_state, [col("category", "text"), col("revenue", "currency")], rows))
    prompt = mock_llm.invoke.call_args.args[0][0].content
    assert "Books" not in prompt and "First rows" not in prompt


def test_a_failing_finding_call_leaves_the_finding_empty(mock_llm, make_state) -> None:
    mock_llm.finding = RuntimeError("model down")
    update = make_format_result_node(mock_llm)(result_state(make_state, [col("n", "integer")], [{"n": 1}]))
    assert update["finding"] is None and update["status"] == "success"  # the answer still shows


def test_the_finding_is_one_clean_line(mock_llm, make_state) -> None:
    mock_llm.finding = "  Books\n led   the quarter.  \n"
    update = make_format_result_node(mock_llm)(result_state(make_state, [col("n", "integer")], [{"n": 1}]))
    assert update["finding"] == "Books led the quarter."


def test_number_chart_for_a_single_numeric_value(mock_llm, make_state) -> None:
    update = make_format_result_node(mock_llm)(result_state(make_state, [col("total", "currency", "Total revenue")], [{"total": 611326.55}]))
    assert update["chart_spec"] == {
        "kind": "number", "title": "Which product category had the highest revenue growth over…",
        "valueKey": "total", "valueLabel": "Total revenue", "unit": "currency",
    }  # fmt: skip
    assert update["no_chart_reason"] is None


def test_number_chart_uses_the_text_column_as_its_caption(mock_llm, make_state) -> None:
    update = make_format_result_node(mock_llm)(
        result_state(make_state, [col("name", "text"), col("growth_rate", "percent")], [{"name": "Office Supplies", "growth_rate": 57.6}])
    )
    assert update["chart_spec"]["kind"] == "number" and update["chart_spec"]["caption"] == "Office Supplies"
    assert update["chart_spec"]["unit"] == "percent"


def test_bar_chart_for_categories_and_a_number(mock_llm, make_state) -> None:
    rows = [{"category": "Books", "revenue": 5.0}, {"category": "Toys", "revenue": 9.0}]
    update = make_format_result_node(mock_llm)(result_state(make_state, [col("category", "text", "Category"), col("revenue", "currency", "Revenue")], rows))
    spec = update["chart_spec"]
    assert (spec["kind"], spec["categoryKey"], spec["categoryLabel"], spec["valueKey"], spec["valueLabel"], spec["unit"]) == (
        "bar", "category", "Category", "revenue", "Revenue", "currency",
    )  # fmt: skip


@pytest.mark.parametrize("first", ["2025", "2026-Q3", "2026-07", "2026-07-01", "2026-07-01 09:30:00", "Jul 2026", "July 2026"])
def test_line_chart_for_date_like_categories(mock_llm, make_state, first) -> None:
    rows = [{"period": first, "orders": 1}, {"period": "2027", "orders": 2}]
    rows[1]["period"] = {"2025": "2026", "2026-Q3": "2026-Q4", "2026-07": "2026-08"}.get(first, first)
    update = make_format_result_node(mock_llm)(result_state(make_state, [col("period", "text", "Month"), col("orders", "integer", "Orders")], rows))
    spec = update["chart_spec"]
    assert (spec["kind"], spec["xKey"], spec["xLabel"], spec["yKey"], spec["unit"]) == ("line", "period", "Month", "orders", "integer")


def test_table_only_when_no_rule_matches(mock_llm, make_state) -> None:
    rows = [{"name": "Ann", "email": "a", "country": "FR"}, {"name": "Bo", "email": "b", "country": "DE"}]
    update = make_format_result_node(mock_llm)(result_state(make_state, [col("name", "text"), col("email", "text"), col("country", "text")], rows))
    assert update["chart_spec"] is None and update["no_chart_reason"] == "Results are best shown as a table."


def test_table_only_when_there_are_too_many_categories_for_bars(mock_llm, make_state) -> None:
    rows = [{"name": f"Product {i}", "units": i} for i in range(200)]
    update = make_format_result_node(mock_llm)(result_state(make_state, [col("name", "text"), col("units", "integer")], rows))
    assert update["chart_spec"] is None


def test_table_only_for_two_numbers_in_one_row(mock_llm, make_state) -> None:
    update = make_format_result_node(mock_llm)(result_state(make_state, [col("a", "currency"), col("b", "currency")], [{"a": 1.0, "b": 2.0}]))
    assert update["chart_spec"] is None


def test_a_first_attempt_is_a_success_and_a_later_one_is_retried(mock_llm, make_state) -> None:
    node = make_format_result_node(mock_llm)
    columns, rows = [col("n", "integer")], [{"n": 1}]
    assert node(result_state(make_state, columns, rows, retry_count=1))["status"] == "success"
    assert node(result_state(make_state, columns, rows, retry_count=2))["status"] == "retried"
    assert node(result_state(make_state, columns, rows, retry_count=3))["status"] == "retried"


def test_short_title() -> None:
    assert short_title("How many customers?") == "How many customers"
    long = short_title("Which product category had the highest revenue growth over the last quarter?")
    assert len(long) <= 60 and long.endswith("…")


# --------------------------------------------------------------------------- terminal nodes and helpers


def test_awaiting_approval_explains_why(make_state) -> None:
    validation = approved(sensitive_columns=["customers.email"], needs_approval=True, warnings=["Query has 5 joins — a reviewer will need to approve it."])
    update = awaiting_approval_node(make_state(validation_result=validation, trail=[{"id": "validated", "state": "done", "summary": "ok", "details": []}]))
    assert update["status"] == "awaiting_approval"
    steps = {s["id"]: s for s in update["trail"]}
    assert [s["id"] for s in update["trail"]] == ["validated", "approved", "executed"]
    assert steps["approved"]["state"] == "waiting" and steps["executed"]["state"] == "pending"
    assert any("customers.email" in d["text"] for d in steps["approved"]["details"])
    assert any("5 joins" in d["text"] for d in steps["approved"]["details"])


def test_blocked_node(make_state) -> None:
    update = blocked_node(make_state(validation_result={"errors": ["Only SELECT statements are allowed. Got: Delete."]}))
    assert update["status"] == "blocked"
    assert update["error"] == {"title": "Blocked by validation", "message": "Only SELECT statements are allowed. Got: Delete. The query was not run."}
    steps = {s["id"]: s["state"] for s in update["trail"]}
    assert steps == {"validated": "blocked", "executed": "skipped"}


def test_failed_node_distinguishes_validation_from_execution(make_state) -> None:
    unusable = failed_node(make_state(attempts=[attempt(), attempt()]))
    assert unusable["status"] == "failed" and "No valid query" in unusable["error"]["message"] and "2 attempts" in unusable["error"]["message"]
    assert {s["id"]: s["state"] for s in unusable["trail"]} == {"validated": "failed", "executed": "skipped"}

    execution = failed_node(make_state(attempts=[attempt(execution_error='column "x" does not exist')]))
    assert 'column "x" does not exist' in execution["error"]["message"]
    assert {s["id"]: s["state"] for s in execution["trail"]} == {"executed": "failed"}


def test_put_step_keeps_the_order_and_does_not_mutate() -> None:
    original = [{"id": "validated", "state": "done", "summary": "v", "details": []}]
    updated = put_step(original, "generated", state="done", summary="g", extra=[nodes.detail("x")])
    assert [s["id"] for s in updated] == ["generated", "validated"]
    assert original == [{"id": "validated", "state": "done", "summary": "v", "details": []}]


@pytest.mark.parametrize(
    "text,expected",
    [
        ("```sql\nSELECT 1\n```", "SELECT 1"),
        ("```sql\nSELECT 1", "SELECT 1"),  # the closing fence is missing
        ("SELECT 1 ```", "SELECT 1"),
        ("no sql here", None),
        ("", None),
    ],
)
def test_extract_sql(text, expected) -> None:
    assert extract_sql(text) == expected


def test_choose_chart_directly() -> None:
    chart, reason = choose_chart("q", [], [])
    assert chart is None and reason == "Results are best shown as a table."
