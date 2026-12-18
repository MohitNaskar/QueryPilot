"""Turn database rows into the JSON shapes the frontend expects (snake_case, ISO dates, string ids)."""

from __future__ import annotations

from datetime import datetime

from app.models.app import AuditLog, QueryApproval, QueryRun
from app.schemas.approvals import ApprovalListItem
from app.schemas.audit import AuditEntryResponse
from app.schemas.query import (
    ApprovalInfoSchema,
    CostEstimateSchema,
    QueryRunResponse,
    RunSummaryResponse,
    SqlAttemptSchema,
)

ZERO_ESTIMATE = {"rows_scanned": 0, "plan_cost": 0.0, "estimated_seconds": 0.0}


def iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def estimate_schema(estimate: dict | None) -> CostEstimateSchema:
    return CostEstimateSchema(**{**ZERO_ESTIMATE, **(estimate or {})})


def approval_info(approval: QueryApproval | None) -> ApprovalInfoSchema | None:
    if approval is None:
        return None
    return ApprovalInfoSchema(
        reason=approval.reason,
        estimate=estimate_schema(approval.estimate),
        status=approval.status,
        decided_by=approval.decided_by.name if approval.decided_by else None,
        decided_at=iso(approval.decided_at),
        rejection_reason=approval.rejection_reason,
    )


def last_sql(run: QueryRun) -> str | None:
    """The SQL that was (or would be) executed: the last attempt's rewritten form."""
    if not run.attempts:
        return None
    last = run.attempts[-1]
    return last.rewritten_sql or last.sql


def run_to_response(run: QueryRun) -> QueryRunResponse:
    blocked = None
    if run.status == "blocked":
        reasons = run.attempts[-1].validation_errors if run.attempts else []
        error = run.error or {}
        blocked = {
            "rule": (reasons[0] if reasons else error.get("title", "Blocked by validation")),
            "explanation": error.get("message", ""),
        }
    return QueryRunResponse(
        id=run.run_id,
        question=run.question,
        asked_by_id=str(run.user_id),
        asked_by_name=run.user.name,
        created_at=iso(run.created_at) or "",
        status=run.status,
        finding=run.finding,
        attempts=[
            SqlAttemptSchema(
                sql=a.sql,
                rewritten_sql=a.rewritten_sql,
                validation_errors=list(a.validation_errors or []),
                execution_error=a.execution_error,
            )
            for a in run.attempts
        ],
        columns=run.columns,
        rows=run.rows,
        chart=run.chart_spec,
        no_chart_reason=run.no_chart_reason,
        trail=run.trail or [],
        execution_ms=run.execution_ms,
        approval=approval_info(run.approval),
        blocked=blocked,
        error=run.error,
    )


def run_to_summary(run: QueryRun) -> RunSummaryResponse:
    return RunSummaryResponse(
        id=run.run_id,
        question=run.question,
        asked_by_name=run.user.name,
        created_at=iso(run.created_at) or "",
        status=run.status,
        row_count=getattr(run, "row_count", None),
    )


def approval_to_list_item(approval: QueryApproval) -> ApprovalListItem:
    run = approval.query_run
    return ApprovalListItem(
        run_id=run.run_id,
        question=run.question,
        requested_by=approval.requested_by.name,
        requested_at=iso(approval.created_at) or "",
        sql=last_sql(run),
        reason=approval.reason,
        estimate=estimate_schema(approval.estimate),
        sensitive_columns=list(run.sensitive_columns or []),
    )


def audit_to_response(entry: AuditLog) -> AuditEntryResponse:
    return AuditEntryResponse(
        id=str(entry.id),
        at=iso(entry.at) or "",
        user_id=str(entry.user_id),
        user_name=entry.user_name,
        action=entry.action,
        target_id=str(entry.target_id) if entry.target_id is not None else None,
        target_name=entry.target_name,
        detail=entry.detail,
        meta=entry.meta,
    )
