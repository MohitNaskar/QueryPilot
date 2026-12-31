"""SQLAlchemy models for the application database (querypilot): accounts, sessions, the audit log and
the persisted query runs.

Passwords are stored only as Argon2id hashes. Refresh tokens are stored only as SHA-256 digests.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Identity, Index, Integer, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import AppBase

ROLES = ("analyst", "reviewer", "admin")
STATUSES = ("pending", "active", "rejected", "deactivated")
RUN_STATUSES = (
    "running", "success", "retried", "awaiting_approval", "rejected", "blocked", "failed", "timed_out", "no_rows", "cancelled",
)  # fmt: skip
APPROVAL_STATUSES = ("pending", "approved", "rejected")

Timestamp = DateTime(timezone=True)
# A Python None must be stored as SQL NULL, not as the JSON value null (SQLAlchemy's default for JSON).
NullableJSONB = JSONB(none_as_null=True)


def one_of(column: str, values: tuple[str, ...], name: str) -> CheckConstraint:
    allowed = ", ".join(f"'{value}'" for value in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=name)


class User(AppBase):
    __tablename__ = "users"
    __table_args__ = (
        one_of("role", ROLES, "role_valid"),
        one_of("status", STATUSES, "status_valid"),
        # An account that can sign in always has a role.
        CheckConstraint("status <> 'active' OR role IS NOT NULL", name="active_has_role"),
        # email is already indexed by its UNIQUE constraint.
        Index("ix_users_status", "status"),
        Index("ix_users_created_at", "created_at"),
        Index("ix_users_decided_by_id", "decided_by_id"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(always=False), primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'pending'"))
    # Why the person asked for access (free text, render as text only).
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    decided_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    deactivated_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        Timestamp, nullable=False, server_default=func.now(), onupdate=func.now()
    )

    decided_by: Mapped[User | None] = relationship(remote_side=[id], foreign_keys=[decided_by_id])


class RefreshToken(AppBase):
    __tablename__ = "refresh_tokens"
    __table_args__ = (Index("ix_refresh_tokens_user_id_expires_at", "user_id", "expires_at"),)

    id: Mapped[int] = mapped_column(Integer, Identity(always=False), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    # SHA-256 of the raw token. The raw token only ever exists in the cookie.
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(Timestamp, nullable=False)
    created_at: Mapped[datetime] = mapped_column(Timestamp, nullable=False, server_default=func.now())


class AuditLog(AppBase):
    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_at", "at"),
        Index("ix_audit_logs_user_id", "user_id"),
        Index("ix_audit_logs_action", "action"),
        Index("ix_audit_logs_target_id", "target_id"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(always=False), primary_key=True)
    at: Mapped[datetime] = mapped_column(Timestamp, nullable=False, server_default=func.now())
    # Who performed the action. No cascade: audit entries must outlive everything else.
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    user_name: Mapped[str] = mapped_column(Text, nullable=False)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    # The account the action was performed on, if any (a plain id, so history survives edits).
    target_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    target_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Action-specific data. Null for account actions. For query actions:
    # {question, status, sql, row_count, duration_ms, run_id}. Never result rows.
    meta: Mapped[dict[str, Any] | None] = mapped_column(NullableJSONB, nullable=True)


class QueryRun(AppBase):
    """One question asked of the agent, and its outcome."""

    __tablename__ = "query_runs"
    __table_args__ = (
        one_of("status", RUN_STATUSES, "status_valid"),
        Index("ix_query_runs_user_id", "user_id"),
        Index("ix_query_runs_status", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(always=False), primary_key=True)
    run_id: Mapped[str] = mapped_column(Text, nullable=False, unique=True)  # UUID, AgentState.run_id
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    finding: Mapped[str | None] = mapped_column(Text, nullable=True)
    chart_spec: Mapped[dict[str, Any] | None] = mapped_column(NullableJSONB, nullable=True)
    no_chart_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    columns: Mapped[list[Any] | None] = mapped_column(NullableJSONB, nullable=True)
    # Up to 1,000 analytics rows. A query that reads sensitive columns only runs after a reviewer
    # approved it, and then its rows are stored here so the requester can open the answer.
    rows: Mapped[list[Any] | None] = mapped_column(NullableJSONB, nullable=True)
    row_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    execution_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error: Mapped[dict[str, Any] | None] = mapped_column(NullableJSONB, nullable=True)
    trail: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    sensitive_columns: Mapped[list[Any] | None] = mapped_column(NullableJSONB, nullable=True)  # ["table.column", ...]
    cost_estimate: Mapped[dict[str, Any] | None] = mapped_column(NullableJSONB, nullable=True)
    # The full agent state while status = 'awaiting_approval'. Cleared as soon as the run finishes.
    saved_state: Mapped[dict[str, Any] | None] = mapped_column(NullableJSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, nullable=False, server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)

    user: Mapped[User] = relationship(foreign_keys=[user_id])
    attempts: Mapped[list[QueryAttempt]] = relationship(
        back_populates="query_run", order_by="QueryAttempt.attempt_number", cascade="all, delete-orphan", passive_deletes=True
    )
    approval: Mapped[QueryApproval | None] = relationship(back_populates="query_run", uselist=False)


Index("ix_query_runs_created_at", QueryRun.created_at.desc())


class QueryAttempt(AppBase):
    __tablename__ = "query_attempts"
    # The pair is unique so attempts can be upserted; it also serves lookups by query_run_id.
    __table_args__ = (UniqueConstraint("query_run_id", "attempt_number", name="uq_query_attempts_query_run_id_attempt_number"),)

    id: Mapped[int] = mapped_column(Integer, Identity(always=False), primary_key=True)
    query_run_id: Mapped[int] = mapped_column(ForeignKey("query_runs.id", ondelete="CASCADE"), nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    sql: Mapped[str] = mapped_column(Text, nullable=False)  # raw model output
    rewritten_sql: Mapped[str | None] = mapped_column(Text, nullable=True)  # the validator's output
    validation_errors: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    execution_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, nullable=False, server_default=func.now())

    query_run: Mapped[QueryRun] = relationship(back_populates="attempts")


class PasswordResetToken(AppBase):
    __tablename__ = "password_reset_tokens"
    __table_args__ = (Index("ix_password_reset_tokens_user_id", "user_id", "used_at", "expires_at"),)

    id: Mapped[int] = mapped_column(Integer, Identity(always=False), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    # SHA-256 of the raw token. The raw token only ever appears in the email link fragment.
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, nullable=False, server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(Timestamp, nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)


class QueryApproval(AppBase):
    """A reviewer's decision on a query that needed approval."""

    __tablename__ = "query_approvals"
    __table_args__ = (
        one_of("status", APPROVAL_STATUSES, "status_valid"),
        Index("ix_query_approvals_status", "status"),
        Index("ix_query_approvals_requested_by_id", "requested_by_id"),
        Index("ix_query_approvals_decided_by_id", "decided_by_id"),
    )

    id: Mapped[int] = mapped_column(Integer, Identity(always=False), primary_key=True)
    query_run_id: Mapped[int] = mapped_column(ForeignKey("query_runs.id"), nullable=False, unique=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)  # why approval is needed
    estimate: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)  # rows_scanned, plan_cost, estimated_seconds
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'pending'"))
    requested_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    decided_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, nullable=False, server_default=func.now())

    query_run: Mapped[QueryRun] = relationship(back_populates="approval")
    requested_by: Mapped[User] = relationship(foreign_keys=[requested_by_id])
    decided_by: Mapped[User | None] = relationship(foreign_keys=[decided_by_id])
