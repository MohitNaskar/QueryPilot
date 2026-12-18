"""Request and response models for /query."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.security.policy import MAX_SQL_LENGTH


class ValidateRequest(BaseModel):
    sql: str = Field(..., min_length=1, max_length=MAX_SQL_LENGTH)


class CostEstimateSchema(BaseModel):
    rows_scanned: int
    plan_cost: float
    estimated_seconds: float


class ValidateResponse(BaseModel):
    valid: bool
    sql: str | None
    errors: list[str]
    warnings: list[str]
    sensitive_columns: list[str]
    needs_approval: bool
    cost_estimate: CostEstimateSchema | None


class AskRequest(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2_000)]


class SqlAttemptSchema(BaseModel):
    sql: str
    rewritten_sql: str | None
    validation_errors: list[str]
    execution_error: str | None


class ApprovalInfoSchema(BaseModel):
    reason: str
    estimate: CostEstimateSchema
    status: str  # pending / approved / rejected
    decided_by: str | None
    decided_at: str | None
    rejection_reason: str | None


class QueryRunResponse(BaseModel):
    id: str  # the run_id
    question: str
    asked_by_id: str
    asked_by_name: str
    created_at: str
    status: str
    finding: str | None
    attempts: list[SqlAttemptSchema]
    columns: list[dict] | None
    rows: list[dict] | None
    chart: dict | None
    no_chart_reason: str | None
    trail: list[dict]
    execution_ms: int | None
    approval: ApprovalInfoSchema | None
    blocked: dict | None  # {rule, explanation} when status is 'blocked'
    error: dict | None  # {title, message}


class RunSummaryResponse(BaseModel):
    id: str
    question: str
    asked_by_name: str
    created_at: str
    status: str
    row_count: int | None


class HistoryResponse(BaseModel):
    items: list[RunSummaryResponse]
    total: int
    limit: int
    offset: int
