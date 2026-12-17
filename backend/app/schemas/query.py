"""Request and response models for /query."""

from __future__ import annotations

from pydantic import BaseModel, Field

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
