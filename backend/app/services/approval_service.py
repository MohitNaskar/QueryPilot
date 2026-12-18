"""Approvals: parking a query that needs a reviewer, and resuming or rejecting it."""

from __future__ import annotations

import copy
import dataclasses
import logging
from collections.abc import Callable
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, defer, joinedload, selectinload

from app.models.app import QueryApproval, QueryRun, User
from app.security import validate as default_validator
from app.services import audit_service
from app.services.query_run_service import now, to_json
from app.services.user_service import ServiceError

logger = logging.getLogger(__name__)

ZERO_ESTIMATE = {"rows_scanned": 0, "plan_cost": 0.0, "estimated_seconds": 0.0}


def describe_reason(validation: dict[str, Any]) -> str:
    """Why a reviewer has to approve this query, in a sentence for the Approvals screen."""
    parts = []
    if validation.get("sensitive_columns"):
        parts.append("Reads sensitive columns: " + ", ".join(validation["sensitive_columns"]) + ".")
    parts += [w for w in validation.get("warnings", []) if "large" in w or "joins" in w]
    return " ".join(parts) or "A reviewer must approve this query."


def mark_step(trail: list[dict], step_id: str, *, state: str, summary: str, note: dict | None = None) -> list[dict]:
    """A copy of the trail with one step's state and summary changed (and a detail line appended)."""
    steps = [{**s, "details": list(s.get("details", []))} for s in trail]
    for step in steps:
        if step["id"] == step_id:
            step["state"], step["summary"] = state, summary
            if note:
                step["details"].append(note)
    return steps


def create_approval(db: Session, run: QueryRun, state: dict[str, Any]) -> QueryApproval:
    """Park a run that needs approval: a pending approval row, and the whole agent state so it can resume."""
    validation = state.get("validation_result") or {}
    approval = QueryApproval(
        query_run_id=run.id,
        reason=describe_reason(validation),
        estimate=to_json(validation.get("cost_estimate") or ZERO_ESTIMATE),
        status="pending",
        requested_by_id=run.user_id,
    )
    run.saved_state = to_json(state)
    db.add(approval)
    db.flush()
    return approval


def get_approval_by_run_id(db: Session, query_run_id: int) -> QueryApproval | None:
    return db.scalar(select(QueryApproval).where(QueryApproval.query_run_id == query_run_id))


def list_pending_approvals(db: Session, limit: int, offset: int) -> tuple[list[QueryApproval], int]:
    """Pending approvals, oldest first, with their run, attempts and requester loaded."""
    condition = QueryApproval.status == "pending"
    total = db.scalar(select(func.count()).select_from(QueryApproval).where(condition)) or 0
    query = (
        select(QueryApproval)
        .where(condition)
        .options(
            joinedload(QueryApproval.query_run).options(
                defer(QueryRun.saved_state), defer(QueryRun.rows), selectinload(QueryRun.attempts)
            ),
            joinedload(QueryApproval.requested_by),
        )
        .order_by(QueryApproval.created_at.asc(), QueryApproval.id.asc())
        .limit(limit)
        .offset(offset)
    )
    return list(db.scalars(query).unique()), total


def _lock_pending(db: Session, approval: QueryApproval, reviewer: User) -> QueryApproval:
    """Lock the approval row and check that this reviewer may decide it now.

    The row lock makes the second of two simultaneous decisions wait, see the first one's result and
    get a 409, so a query is never approved twice."""
    locked = db.execute(
        select(QueryApproval).where(QueryApproval.id == approval.id).with_for_update().execution_options(populate_existing=True)
    ).scalar_one()
    if locked.requested_by_id == reviewer.id:
        raise ServiceError(403, "You cannot decide your own query.")
    if locked.status != "pending":
        raise ServiceError(409, "This query has already been decided.")
    return locked


def approve(
    db: Session,
    approval: QueryApproval,
    reviewer: User,
    agent: Any,
    validator: Callable[[str], Any] = default_validator,
) -> dict[str, Any]:
    """Approve a parked query and run it. Returns the final agent state (the caller saves it).

    The decision is committed before the agent runs, so no lock is held while it works, and it is
    recorded even if the run then fails.
    """
    locked = _lock_pending(db, approval, reviewer)
    run = locked.query_run
    if run.status != "awaiting_approval" or not run.saved_state:
        raise ServiceError(409, "This query is no longer waiting for approval.")

    state: dict[str, Any] = copy.deepcopy(run.saved_state)
    # The identity of the run comes from its own row, never from the stored state.
    state["run_id"], state["user_id"], state["question"] = run.run_id, run.user_id, run.question

    locked.status, locked.decided_by_id, locked.decided_at = "approved", reviewer.id, now()
    state["trail"] = mark_step(
        state.get("trail", []), "approved", state="done", summary=f"Approved by {reviewer.name}",
        note={"text": f"Approved by {reviewer.name}.", "outcome": "pass"},
    )  # fmt: skip
    requester = run.user
    audit_service.write(
        db, reviewer, audit_service.QUERY_APPROVED, requester.id, requester.name,
        meta={"run_id": run.run_id, "question": run.question},
    )  # fmt: skip

    # The agent skips validation when it resumes. A stored row is not trusted for that: the SQL is
    # validated again now, and it must still be exactly what the reviewer was shown (the last attempt).
    parked_sql = (state.get("validation_result") or {}).get("sql")
    shown_sql = run.attempts[-1].rewritten_sql if run.attempts else None
    recheck = validator(parked_sql) if parked_sql else None
    if recheck is None or not recheck.valid or recheck.sql != parked_sql or parked_sql != shown_sql:
        logger.warning("Approved query %s no longer passes validation; it was not run.", run.run_id)
        state["status"] = "blocked"
        state["error"] = {
            "title": "Blocked by validation",
            "message": "The query no longer passes the safety checks, so it was not run.",
        }
        state["trail"] = mark_step(state["trail"], "executed", state="skipped", summary="Not run")
        db.commit()
        return state
    state["validation_result"] = dataclasses.asdict(recheck)
    state["approval_granted"] = True
    state["skip_to_execution"] = True
    db.commit()

    try:
        return agent.invoke(state)
    except Exception as error:  # a crash is a failed run, never an unhandled error
        logger.warning("Resuming query %s failed (%s).", run.run_id, type(error).__name__)
        state["status"] = "failed"
        state["error"] = {"title": "Could not run the approved query", "message": "An unexpected error stopped the run."}
        state["trail"] = mark_step(state["trail"], "executed", state="failed", summary="Failed")
        return state


def reject(db: Session, approval: QueryApproval, reviewer: User, reason: str) -> QueryRun:
    """Reject a parked query. The run is finished as 'rejected' and the parked state is discarded."""
    locked = _lock_pending(db, approval, reviewer)
    run = locked.query_run
    locked.status, locked.rejection_reason = "rejected", reason
    locked.decided_by_id, locked.decided_at = reviewer.id, now()

    run.status, run.completed_at, run.saved_state = "rejected", now(), None
    trail = mark_step(
        list(run.trail), "approved", state="rejected", summary=f"Rejected by {reviewer.name}",
        note={"text": reason, "outcome": "fail"},
    )  # fmt: skip
    run.trail = mark_step(trail, "executed", state="skipped", summary="Not run")

    requester = run.user
    audit_service.write(
        db, reviewer, audit_service.QUERY_REJECTED, requester.id, requester.name, detail=reason,
        meta={"run_id": run.run_id, "question": run.question, "reason": reason},
    )  # fmt: skip
    db.commit()
    return run
