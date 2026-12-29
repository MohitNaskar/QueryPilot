"""The agent's shared state (a LangGraph TypedDict)."""

from __future__ import annotations

from typing import Any, TypedDict


class SqlAttempt(TypedDict):
    sql: str  # raw SQL from the model (before the validator rewrites it)
    rewritten_sql: str | None  # the validator's output SQL
    validation_errors: list[str]
    execution_error: str | None


class TrailStepDict(TypedDict):
    id: str  # "generated" | "validated" | "approved" | "executed"
    state: str  # "done"|"running"|"pending"|"waiting"|"blocked"|"failed"|"rejected"|"skipped"
    summary: str
    details: list[dict]  # {text, outcome}; outcome is "pass" | "fail" | "warn" | "info"


class AgentState(TypedDict):
    # Inputs (set by the caller, never modified by nodes)
    question: str
    run_id: str
    user_id: int
    user_role: str  # "analyst" | "reviewer" — reviewers bypass the approval gate
    max_retries: int  # default 2

    # Built once
    schema_context: str | None

    # Accumulates across retries. retry_count is the number of SQL attempts made so far (it goes up
    # by one every time the model is asked), so "retried" means retry_count > 1.
    attempts: list[SqlAttempt]
    retry_count: int

    # Set by validate_sql
    validation_result: dict | None  # serialised ValidationResult

    # Set by execute_sql
    rows: list[dict[str, Any]] | None
    columns: list[dict[str, Any]] | None  # {key, label, kind}
    execution_ms: int | None

    # Set by format_result
    finding: str | None
    chart_spec: dict | None
    no_chart_reason: str | None

    # Final
    status: str  # running|success|retried|awaiting_approval|blocked|failed|timed_out|no_rows
    trail: list[TrailStepDict]
    error: dict | None  # {title, message}

    # Resuming after a reviewer approved a query that was waiting (set by the backend, never by a node)
    approval_granted: bool  # the approval endpoint sets this before resuming
    skip_to_execution: bool  # with approval_granted: do not regenerate or re-validate, just run it

    # Injected by the backend before invoking the graph; never modified by nodes.
    # cancel_check() returns True if the user cancelled the run mid-flight.
    cancel_check: Any  # Callable[[], bool] | None

    # Set by reviewer_bypass_node when a reviewer's own query skips the approval gate.
    # The backend reads this flag and writes a dedicated audit entry for every bypass.
    reviewer_bypassed_approval: bool


def initial_state(question: str, run_id: str, user_id: int, user_role: str, max_retries: int = 2) -> AgentState:
    """A fresh state for one run."""
    return {
        "question": question,
        "run_id": run_id,
        "user_id": user_id,
        "user_role": user_role,
        "max_retries": max_retries,
        "schema_context": None,
        "attempts": [],
        "retry_count": 0,
        "validation_result": None,
        "rows": None,
        "columns": None,
        "execution_ms": None,
        "finding": None,
        "chart_spec": None,
        "no_chart_reason": None,
        "status": "running",
        "trail": [],
        "error": None,
        "approval_granted": False,
        "skip_to_execution": False,
        "cancel_check": None,
        "reviewer_bypassed_approval": False,
    }
