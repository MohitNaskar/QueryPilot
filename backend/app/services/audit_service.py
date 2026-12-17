"""Audit trail for account actions. Never put passwords, tokens or other secrets in `detail`."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.app import AuditLog, User

ACCOUNT_SIGNUP = "account.signup"
ACCOUNT_APPROVED = "account.approved"
ACCOUNT_REJECTED = "account.rejected"
ACCOUNT_ROLE_CHANGED = "account.role_changed"
ACCOUNT_DEACTIVATED = "account.deactivated"
ACCOUNT_REACTIVATED = "account.reactivated"
ACCOUNT_PASSWORD_CHANGED = "account.password_changed"


def write(
    db: Session,
    actor: User,
    action: str,
    target_id: int | None = None,
    target_name: str | None = None,
    detail: str | None = None,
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
    )
    db.add(entry)
    db.flush()
    return entry
