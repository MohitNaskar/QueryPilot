"""Request and response models for /approvals."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, StringConstraints

from app.schemas.query import CostEstimateSchema


class ApprovalListItem(BaseModel):
    run_id: str
    question: str
    requested_by: str
    requested_at: str
    sql: str | None  # the last rewritten SQL: exactly what will run if approved
    reason: str
    estimate: CostEstimateSchema
    sensitive_columns: list[str]


class ApprovalsListResponse(BaseModel):
    items: list[ApprovalListItem]
    total: int


class ApproveRequest(BaseModel):
    """Approving needs no body."""


class RejectApprovalRequest(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=500)]
