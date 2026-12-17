"""All database operations for accounts and refresh tokens.

State changes (approve, reject, ...) and their audit entries are committed in one transaction.
Rule violations raise ServiceError; the API layer turns it into an HTTP response.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.models.app import RefreshToken, User
from app.services import audit_service


class ServiceError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _now() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------


def get_user_by_id(db: Session, user_id: int) -> User | None:
    return db.get(User, user_id)


def get_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email.strip().lower()))


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_users(db: Session, status: str | None = None, role: str | None = None, search: str | None = None) -> list[User]:
    """Pending requests first, then newest first."""
    query = select(User).options(joinedload(User.decided_by))
    if status:
        query = query.where(User.status == status)
    if role:
        query = query.where(User.role == role)
    if search and search.strip():
        pattern = f"%{_escape_like(search.strip())}%"
        query = query.where(or_(User.name.ilike(pattern, escape="\\"), User.email.ilike(pattern, escape="\\")))
    query = query.order_by((User.status == "pending").desc(), User.created_at.desc(), User.id.desc())
    return list(db.scalars(query).unique())


# ---------------------------------------------------------------------------
# Sign-up
# ---------------------------------------------------------------------------


def create_pending_user(db: Session, name: str, email: str, password_hash: str, reason: str) -> User:
    """Add a pending account (flushed, not committed). Raises ServiceError 409 if the email is taken."""
    user = User(name=name, email=email.strip().lower(), password_hash=password_hash, reason=reason, status="pending")
    try:
        with db.begin_nested():  # a savepoint: a duplicate does not poison the whole transaction
            db.add(user)
            db.flush()
    except IntegrityError as error:
        raise ServiceError(409, "An account with this email already exists.") from error
    return user


# ---------------------------------------------------------------------------
# Administration
# ---------------------------------------------------------------------------


def _lock_active_admins(db: Session) -> list[User]:
    """Lock every active admin row so two simultaneous requests cannot both remove an admin."""
    return list(
        db.scalars(select(User).where(User.status == "active", User.role == "admin").order_by(User.id).with_for_update())
    )


def approve_user(db: Session, target: User, role: str, decided_by: User) -> User:
    if target.status != "pending":
        raise ServiceError(409, "Only pending requests can be approved.")
    target.status = "active"
    target.role = role
    target.decided_by_id = decided_by.id
    target.decided_at = _now()
    target.rejection_reason = None
    audit_service.write(
        db, decided_by, audit_service.ACCOUNT_APPROVED, target.id, target.name, f"Approved as {role}"
    )
    db.commit()
    return target


def reject_user(db: Session, target: User, reason: str, decided_by: User) -> User:
    if target.status != "pending":
        raise ServiceError(409, "Only pending requests can be rejected.")
    target.status = "rejected"
    target.rejection_reason = reason
    target.decided_by_id = decided_by.id
    target.decided_at = _now()
    audit_service.write(db, decided_by, audit_service.ACCOUNT_REJECTED, target.id, target.name, reason)
    db.commit()
    return target


def change_role(db: Session, target: User, new_role: str, changed_by: User) -> User:
    if target.id == changed_by.id:
        raise ServiceError(403, "You cannot change your own role.")
    if target.status != "active":
        raise ServiceError(409, "Only active accounts can change role.")
    if target.role == new_role:
        raise ServiceError(409, "The account already has this role.")
    if target.role == "admin":
        # Demoting an admin must leave at least one active admin (checked under a lock).
        admins = _lock_active_admins(db)
        if not any(a.id != target.id for a in admins):
            raise ServiceError(403, "Cannot remove the last active admin.")
    old_role = target.role
    target.role = new_role
    audit_service.write(
        db, changed_by, audit_service.ACCOUNT_ROLE_CHANGED, target.id, target.name, f"{old_role} → {new_role}"
    )
    db.commit()
    return target


def deactivate_user(db: Session, target: User, by: User) -> User:
    if target.id == by.id:
        raise ServiceError(403, "You cannot deactivate your own account.")
    if target.status != "active":
        raise ServiceError(409, "Only active accounts can be deactivated.")
    if target.role == "admin":
        admins = _lock_active_admins(db)
        if not any(a.id != target.id for a in admins):
            raise ServiceError(403, "Cannot deactivate the last active admin.")
    target.status = "deactivated"
    target.deactivated_at = _now()
    # Immediate sign-out: without a refresh token the session ends when the access token expires,
    # and get_current_user rejects a deactivated account right away.
    db.execute(delete(RefreshToken).where(RefreshToken.user_id == target.id))
    audit_service.write(db, by, audit_service.ACCOUNT_DEACTIVATED, target.id, target.name)
    db.commit()
    return target


def reactivate_user(db: Session, target: User, by: User) -> User:
    if target.status != "deactivated":
        raise ServiceError(409, "Only deactivated accounts can be reactivated.")
    target.status = "active"
    target.deactivated_at = None
    audit_service.write(db, by, audit_service.ACCOUNT_REACTIVATED, target.id, target.name)
    db.commit()
    return target


def count_active_admins(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(User).where(User.status == "active", User.role == "admin")) or 0


# ---------------------------------------------------------------------------
# Refresh tokens
# ---------------------------------------------------------------------------


def create_refresh_token(db: Session, user_id: int, token_hash: str, expires_at: datetime) -> RefreshToken:
    token = RefreshToken(user_id=user_id, token_hash=token_hash, expires_at=expires_at)
    db.add(token)
    db.flush()
    return token


def get_refresh_token(db: Session, token_hash: str) -> RefreshToken | None:
    return db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))


def delete_refresh_token(db: Session, token: RefreshToken) -> bool:
    """Delete one token. False means another request already used it (a replay or a race)."""
    result = db.execute(delete(RefreshToken).where(RefreshToken.id == token.id))
    return result.rowcount == 1


def delete_expired_refresh_tokens(db: Session, user_id: int) -> None:
    db.execute(delete(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.expires_at <= _now()))


def delete_all_refresh_tokens(db: Session, user_id: int) -> None:
    db.execute(delete(RefreshToken).where(RefreshToken.user_id == user_id))
