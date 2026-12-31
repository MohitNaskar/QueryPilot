"""Password reset flow: request a link, verify the token, update the hash.

Security invariants:
  - The raw token only ever appears in the email link fragment (#token=...).
    The fragment is never sent to the server, so only the SHA-256 hash is stored.
  - The response to a reset request is always identical (200 + generic message),
    regardless of whether the email belongs to an active account.
  - Tokens are single-use: used_at is set atomically via SELECT … FOR UPDATE.
  - All refresh tokens are revoked after a successful reset (session revocation).
"""

from __future__ import annotations

import hashlib
import logging
import os
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.auth.hashing import hash_password
from app.core.config import settings
from app.models.app import PasswordResetToken, User
from app.services import audit_service, user_service
from app.services.email_service import EmailSender

logger = logging.getLogger(__name__)

_INVALID_LINK = "This link is invalid or has expired."
_MAX_TOKENS_PER_HOUR = 3  # per email address


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _generate_raw_token() -> str:
    return os.urandom(32).hex()


def request_reset(db: Session, email: str, sender: EmailSender) -> None:
    """Create a reset token and email the link.  Always returns without revealing account existence."""
    user = user_service.get_user_by_email(db, email)
    if user is None or user.status != "active":
        return  # no-op: same response as the success path

    # Per-email rate limit: at most _MAX_TOKENS_PER_HOUR unused, unexpired tokens per hour.
    since = datetime.now(UTC) - timedelta(hours=1)
    recent_count = db.scalar(
        select(func.count())
        .select_from(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.expires_at > datetime.now(UTC),
            PasswordResetToken.created_at > since,
        )
    ) or 0
    if recent_count >= _MAX_TOKENS_PER_HOUR:
        logger.info("Password reset rate limit hit for user_id=%d (not sending email).", user.id)
        return  # same no-op: response is identical to the caller

    # Invalidate any old unused tokens for this user.
    db.execute(
        delete(PasswordResetToken).where(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
        )
    )

    raw = _generate_raw_token()
    expires_at = datetime.now(UTC) + timedelta(minutes=settings.password_reset_token_expire_minutes)
    token = PasswordResetToken(user_id=user.id, token_hash=_hash_token(raw), expires_at=expires_at)
    db.add(token)
    audit_service.write(db, user, audit_service.ACCOUNT_PASSWORD_RESET_REQUESTED)
    db.commit()

    link = f"{settings.frontend_url.rstrip('/')}/reset-password#token={raw}"
    text = (
        f"Hi {user.name},\n\n"
        f"We received a request to reset your QueryPilot password.\n\n"
        f"Click the link below to set a new password (valid for {settings.password_reset_token_expire_minutes} minutes):\n\n"
        f"{link}\n\n"
        f"If you did not request this, you can safely ignore this email.\n\n"
        f"— The QueryPilot team"
    )
    html = (
        f"<p>Hi {user.name},</p>"
        f"<p>We received a request to reset your QueryPilot password.</p>"
        f'<p><a href="{link}">Reset your password</a> (valid for {settings.password_reset_token_expire_minutes} minutes).</p>'
        f"<p>If you did not request this, you can safely ignore this email.</p>"
    )
    try:
        sender.send(to=user.email, subject="Reset your QueryPilot password", text=text, html=html)
    except Exception:
        logger.exception("Failed to send password reset email to user_id=%d.", user.id)
        # Swallow: the token was committed; the user can try again. Don't expose the error.


def reset_password(db: Session, raw_token: str, new_password: str) -> None:
    """Validate the token, update the password hash, revoke all sessions.

    Raises ValueError with _INVALID_LINK for all failure cases (expired, used, unknown).
    """
    token_hash = _hash_token(raw_token)
    now = datetime.now(UTC)

    # Lock the row so a concurrent call with the same token cannot also succeed.
    token = db.scalar(
        select(PasswordResetToken)
        .where(PasswordResetToken.token_hash == token_hash)
        .with_for_update()
    )
    if token is None or token.used_at is not None or token.expires_at <= now:
        raise ValueError(_INVALID_LINK)

    user = user_service.get_user_by_id(db, token.user_id)
    if user is None or user.status != "active":
        raise ValueError(_INVALID_LINK)

    token.used_at = now
    user.password_hash = hash_password(new_password)
    user_service.delete_all_refresh_tokens(db, user.id)
    audit_service.write(db, user, audit_service.ACCOUNT_PASSWORD_RESET_COMPLETED)
    db.commit()


def delete_expired_reset_tokens(db: Session) -> int:
    """Delete used or expired reset tokens. Called from the periodic cleanup thread."""
    result = db.execute(
        delete(PasswordResetToken).where(
            (PasswordResetToken.used_at.is_not(None)) | (PasswordResetToken.expires_at <= datetime.now(UTC))
        )
    )
    db.commit()
    return result.rowcount
