"""Response models for /audit."""

from __future__ import annotations

from pydantic import BaseModel


class AuditEntryResponse(BaseModel):
    id: str
    at: str
    user_id: str
    user_name: str
    action: str
    target_id: str | None
    target_name: str | None
    detail: str | None
    meta: dict | None  # query actions: {question, status, sql, row_count, duration_ms, run_id}


class AuditListResponse(BaseModel):
    items: list[AuditEntryResponse]
    total: int
    limit: int
    offset: int
