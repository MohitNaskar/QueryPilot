"""Audit trail for account and query actions. Never put passwords, tokens, API keys or result rows in
`detail` or `meta`."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.app import AuditLog, User

ACCOUNT_SIGNUP = "account.signup"
ACCOUNT_APPROVED = "account.approved"
ACCOUNT_REJECTED = "account.rejected"
ACCOUNT_ROLE_CHANGED = "account.role_changed"
ACCOUNT_DEACTIVATED = "account.deactivated"
ACCOUNT_REACTIVATED = "account.reactivated"
ACCOUNT_PASSWORD_CHANGED = "account.password_changed"
ACCOUNT_PASSWORD_RESET_REQUESTED = "account.password_reset_requested"
ACCOUNT_PASSWORD_RESET_COMPLETED = "account.password_reset_completed"

QUERY_COMPLETED = "query.completed"
QUERY_APPROVED = "query.approved"
QUERY_REJECTED = "query.rejected"
QUERY_CANCELLED = "query.cancelled"
# A reviewer's own query that bypassed the approval gate (see docs/architecture.md).
QUERY_REVIEWER_BYPASS = "query.reviewer_bypass"


def write(
    db: Session,
    actor: User,
    action: str,
    target_id: int | None = None,
    target_name: str | None = None,
    detail: str | None = None,
    meta: dict[str, Any] | None = None,
) -> AuditLog:
    """Add an audit entry to the current transaction. The caller commits, so the entry and the
    change it describes are saved together or not at all."""
    entry = AuditLog(
        user_id=actor.id,
        user_name=actor.name,
        action=action,
        target_id=target_id,
        target_name=target_name,
        detail=detail,
        meta=meta,
    )
    db.add(entry)
    db.flush()
    return entry


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_entries(
    db: Session,
    *,
    query_only: bool,
    action: str | None,
    search: str | None,
    limit: int,
    offset: int,
) -> tuple[list[AuditLog], int]:
    """Newest first. `query_only` restricts the result to query.* actions (what a reviewer may see).

    `action` is either a family ("query", "account") or an exact action ("query.approved").
    `search` matches the user's name or the question stored in the entry, case-insensitively.
    """
    conditions = []
    if query_only:
        conditions.append(AuditLog.action.like("query.%"))
    if action:
        conditions.append(AuditLog.action == action if "." in action else AuditLog.action.like(f"{_escape_like(action)}.%", escape="\\"))
    if search and search.strip():
        pattern = f"%{_escape_like(search.strip())}%"
        conditions.append(
            or_(AuditLog.user_name.ilike(pattern, escape="\\"), AuditLog.meta["question"].astext.ilike(pattern, escape="\\"))
        )
    total = db.scalar(select(func.count()).select_from(AuditLog).where(*conditions)) or 0
    rows = db.scalars(select(AuditLog).where(*conditions).order_by(AuditLog.at.desc(), AuditLog.id.desc()).limit(limit).offset(offset))
    return list(rows), total
