"""Persistence of query runs: the question, its outcome, every SQL attempt."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, defer, joinedload

from app.models.app import QueryAttempt, QueryRun

# A run in one of these statuses is finished: it gets a completed_at and no longer keeps saved_state.
TERMINAL_STATUSES = frozenset({"success", "retried", "blocked", "failed", "timed_out", "no_rows", "rejected", "cancelled"})


def now() -> datetime:
    return datetime.now(UTC)


def to_json(value: Any) -> Any:
    """A copy made only of JSON types (anything else becomes text), safe to store in a JSONB column."""
    return json.loads(json.dumps(value, default=str))


def create_run(db: Session, run_id: str, user_id: int, question: str) -> QueryRun:
    run = QueryRun(run_id=run_id, user_id=user_id, question=question, status="running", trail=[])
    db.add(run)
    db.flush()
    return run


def update_run_from_state(db: Session, run: QueryRun, state: dict[str, Any]) -> QueryRun:
    """Copy the agent state onto the run. Sets completed_at and clears saved_state once it is finished."""
    validation = state.get("validation_result") or {}
    run.status = state["status"]
    run.finding = state.get("finding")
    run.chart_spec = to_json(state.get("chart_spec"))
    run.no_chart_reason = state.get("no_chart_reason")
    run.columns = to_json(state.get("columns"))
    # Never persist rows for sensitive queries; store only the count.
    rows = state.get("rows")
    run.row_count = len(rows) if rows is not None else None
    if validation.get("sensitive_columns"):
        run.rows = None
    else:
        run.rows = to_json(rows)
    run.execution_ms = state.get("execution_ms")
    run.error = to_json(state.get("error"))
    run.trail = to_json(state.get("trail") or [])
    run.sensitive_columns = to_json(validation.get("sensitive_columns") or None)
    run.cost_estimate = to_json(validation.get("cost_estimate"))
    if run.status in TERMINAL_STATUSES:
        run.completed_at = run.completed_at or now()
        run.saved_state = None  # nothing to resume any more: do not keep stale data
    db.flush()
    return run


def save_attempts(db: Session, run: QueryRun, attempts: list[dict[str, Any]]) -> None:
    """Insert or update one row per attempt, keyed by (query_run_id, attempt_number)."""
    for number, attempt in enumerate(attempts, start=1):
        values = {
            "query_run_id": run.id,
            "attempt_number": number,
            "sql": attempt["sql"],
            "rewritten_sql": attempt.get("rewritten_sql"),
            "validation_errors": to_json(attempt.get("validation_errors") or []),
            "execution_error": attempt.get("execution_error"),
        }
        statement = pg_insert(QueryAttempt).values(**values)
        db.execute(
            statement.on_conflict_do_update(
                index_elements=["query_run_id", "attempt_number"],
                set_={key: statement.excluded[key] for key in ("sql", "rewritten_sql", "validation_errors", "execution_error")},
            )
        )
    db.flush()
    db.expire(run, ["attempts"])


def get_run_by_run_id(db: Session, run_id: str) -> QueryRun | None:
    return db.scalar(select(QueryRun).where(QueryRun.run_id == run_id))


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_runs(
    db: Session,
    user_id: int,
    status: str | None,
    search: str | None,
    limit: int,
    offset: int,
) -> tuple[list[QueryRun], int]:
    """One user's runs, newest first. Each run gets a transient `row_count` (the result rows are not loaded)."""
    conditions = [QueryRun.user_id == user_id]
    if status:
        conditions.append(QueryRun.status == status)
    if search and search.strip():
        conditions.append(QueryRun.question.ilike(f"%{_escape_like(search.strip())}%", escape="\\"))

    total = db.scalar(select(func.count()).select_from(QueryRun).where(*conditions)) or 0
    query = (
        select(QueryRun)
        .where(*conditions)
        .options(defer(QueryRun.rows), defer(QueryRun.saved_state), joinedload(QueryRun.user))
        .order_by(QueryRun.created_at.desc(), QueryRun.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(db.scalars(query).unique()), total
