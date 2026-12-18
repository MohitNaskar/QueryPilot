"""Resuming after approval: generate and validate are skipped, execute and format run. No database."""

from __future__ import annotations

import pytest

from ai.agent.graph import after_execute, after_validate, create_agent
from ai.agent.nodes import make_generate_sql_node, make_validate_sql_node, put_step
from ai.agent.state import initial_state
from tests.agent.conftest import FakeEngine, db_error, timeout_error, valid_result

PARKED_SQL = "SELECT email FROM customers LIMIT 1000"


def parked_state(**overrides):
    """What the backend loads from query_runs.saved_state after a reviewer approved the query."""
    state = initial_state("List customer emails", "run-9", 4)
    state.update(
        schema_context="SCHEMA",
        attempts=[{"sql": "SELECT email FROM customers", "rewritten_sql": PARKED_SQL, "validation_errors": [], "execution_error": None}],
        retry_count=1,
        validation_result={"valid": True, "sql": PARKED_SQL, "errors": [], "warnings": [], "sensitive_columns": ["customers.email"],
                           "needs_approval": True, "cost_estimate": None},  # fmt: skip
        status="awaiting_approval",
        approval_granted=True,
        skip_to_execution=True,
    )
    trail = put_step([], "generated", state="done", summary="SQL written (attempt 1)")
    trail = put_step(trail, "validated", state="done", summary="Checked")
    trail = put_step(trail, "approved", state="done", summary="Approved by Riley")
    trail = put_step(trail, "executed", state="pending", summary="Runs after approval")
    state.update(trail=trail)
    state.update(overrides)
    return state


def test_generate_is_skipped_without_calling_the_model(mock_llm) -> None:
    assert make_generate_sql_node(mock_llm)(parked_state()) == {}
    mock_llm.invoke.assert_not_called()


def test_validate_is_skipped_without_calling_the_validator(mock_validator) -> None:
    assert make_validate_sql_node(mock_validator)(parked_state()) == {}
    mock_validator.assert_not_called()


def test_generate_and_validate_still_work_normally_when_the_flag_is_off(mock_llm, mock_validator, make_state) -> None:
    assert make_generate_sql_node(mock_llm)(make_state())["attempts"]
    update = make_validate_sql_node(mock_validator)(make_state(attempts=[{"sql": "SELECT 1", "rewritten_sql": None, "validation_errors": [], "execution_error": None}], retry_count=1))
    assert update["validation_result"]["valid"] is True


def test_after_validate_goes_to_execute_when_resuming() -> None:
    state = parked_state()
    assert after_validate(state) == "execute"
    assert state["validation_result"]["needs_approval"] is True  # it would otherwise have waited again


def test_after_validate_still_waits_without_the_approval_flags() -> None:
    assert after_validate(parked_state(approval_granted=False, skip_to_execution=False)) == "awaiting_approval"
    assert after_validate(parked_state(skip_to_execution=False)) == "execute"  # approved but not resuming: valid, so it runs
    assert after_validate(parked_state(approval_granted=False)) == "awaiting_approval"  # skip alone is not an approval


def test_the_flags_default_to_false() -> None:
    state = initial_state("q", "r", 1)
    assert state["approval_granted"] is False and state["skip_to_execution"] is False


@pytest.fixture
def agent(mock_llm, mock_validator, schema_info):
    def make(engine):
        return create_agent(llm=mock_llm, validator=mock_validator, engine=engine, schema=schema_info)

    return make


def test_full_graph_goes_straight_to_execute_then_format(agent, mock_llm, mock_validator) -> None:
    engine = FakeEngine(names=["email"], rows=[("a@example.com",)])
    state = agent(engine).invoke(parked_state())
    assert state["status"] == "success" and state["rows"] == [{"email": "a@example.com"}]
    assert engine.statements == ["SET TRANSACTION READ ONLY", "SET LOCAL statement_timeout = '10s'", PARKED_SQL]  # the parked SQL ran
    mock_validator.assert_not_called()
    # The model was asked for the one-sentence finding only, never for SQL.
    assert mock_llm.sql_calls == 0
    assert all("Write exactly one sentence" in call.args[0][-1].content for call in mock_llm.invoke.call_args_list)
    assert {s["id"]: s["state"] for s in state["trail"]} == {"generated": "done", "validated": "done", "approved": "done", "executed": "done"}
    assert len(state["attempts"]) == 1  # nothing was added


def test_full_graph_reports_no_rows_and_timeouts_when_resuming(agent) -> None:
    assert agent(FakeEngine(names=["email"], rows=[])).invoke(parked_state())["status"] == "no_rows"
    timed_out = agent(FakeEngine(error=timeout_error())).invoke(parked_state())
    assert timed_out["status"] == "timed_out" and timed_out["error"]["title"] == "The query timed out"


def test_a_database_error_when_resuming_fails_without_looping(agent, mock_llm) -> None:
    """With generate and validate skipped, retrying would re-run the same SQL until the recursion limit."""
    engine = FakeEngine(error=db_error('relation "customers" does not exist'))
    state = agent(engine).invoke(parked_state())
    assert state["status"] == "failed"
    assert 'relation "customers" does not exist' in state["error"]["message"]
    assert len([s for s in engine.statements if s.startswith("SELECT")]) == 1  # it ran once, not repeatedly
    assert mock_llm.invoke.call_count == 0


def test_after_execute_does_not_retry_a_resumed_run() -> None:
    failed = {"execution_error": "boom"}
    resumed = {"status": "awaiting_approval", "attempts": [failed], "retry_count": 1, "max_retries": 2, "skip_to_execution": True}
    normal = {**resumed, "skip_to_execution": False}
    assert after_execute(resumed) == "failed"
    assert after_execute(normal) == "retry"


def test_resuming_without_a_validation_result_runs_nothing(agent) -> None:
    """If the parked validation_result is missing, the execute guard refuses and the run ends as failed."""
    engine = FakeEngine()
    state = agent(engine).invoke(parked_state(validation_result=None))
    assert state["status"] == "failed" and engine.statements == []
    assert state["attempts"][-1]["execution_error"] == "The query was not approved for execution."
