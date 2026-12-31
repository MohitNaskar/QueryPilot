"""Password reset flow: /auth/forgot-password and /auth/reset-password, against real PostgreSQL."""

from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import select

from app.models.app import AuditLog, PasswordResetToken, RefreshToken
from app.services import audit_service
from app.services.password_reset_service import _hash_token, _MAX_TOKENS_PER_HOUR
from tests.conftest import PASSWORD, login

RESET_SENT = "If that email has an account, we've sent a reset link."
RESET_DONE = "Password changed. Sign in with your new password."
INVALID_LINK = "This link is invalid or has expired."


# ---------------------------------------------------------------------------
# helpers


def latest_token(db, user_id: int) -> PasswordResetToken | None:
    return db.scalar(
        select(PasswordResetToken)
        .where(PasswordResetToken.user_id == user_id, PasswordResetToken.used_at.is_(None))
        .order_by(PasswordResetToken.id.desc())
    )


def request_reset(client, email: str):
    return client.post("/auth/forgot-password", json={"email": email})


def do_reset(client, raw_token: str, password: str = "NewP@ssw0rd-secure99"):
    return client.post("/auth/reset-password", json={"token": raw_token, "new_password": password})


# ---------------------------------------------------------------------------
# forgot-password: enumeration protection


def test_unknown_email_returns_same_message(client, make_user) -> None:
    make_user(email="known@example.com")
    r1 = request_reset(client, "known@example.com")
    r2 = request_reset(client, "nobody@example.com")
    assert r1.status_code == r2.status_code == 200
    assert r1.json() == r2.json() == {"message": RESET_SENT}


def test_inactive_accounts_get_no_token(client, db, make_user) -> None:
    for status in ("pending", "rejected", "deactivated"):
        user = make_user(email=f"{status}@example.com", status=status, role=None)
        request_reset(client, user.email)
        db.expire_all()
        assert latest_token(db, user.id) is None


# ---------------------------------------------------------------------------
# happy path


def test_happy_path(client, db, make_user) -> None:
    user = make_user(email="anna@example.com")
    with patch("app.api.routes.auth.get_email_sender") as mock_sender_factory:
        sender = MagicMock()
        mock_sender_factory.return_value = sender
        r = request_reset(client, "anna@example.com")
    assert r.status_code == 200
    sender.send.assert_called_once()
    call_kwargs = sender.send.call_args.kwargs
    assert call_kwargs["to"] == "anna@example.com"
    assert "reset" in call_kwargs["subject"].lower()
    # Reset link must be in email body but NOT contain the token literally as a query param.
    assert "#token=" in call_kwargs["text"]

    db.expire_all()
    token_row = latest_token(db, user.id)
    assert token_row is not None

    # Extract the raw token from the email link.
    link_line = next(line for line in call_kwargs["text"].splitlines() if "#token=" in line)
    raw_token = link_line.strip().split("#token=")[1]

    r2 = do_reset(client, raw_token)
    assert r2.status_code == 200
    assert r2.json() == {"message": RESET_DONE}

    # Old password no longer works, new one does.
    assert login(client, "anna@example.com").status_code == 401
    assert login(client, "anna@example.com", "NewP@ssw0rd-secure99").status_code == 200


# ---------------------------------------------------------------------------
# token reuse / expiry / tampering


def test_token_cannot_be_used_twice(client, db, make_user) -> None:
    user = make_user(email="bob@example.com")
    with patch("app.api.routes.auth.get_email_sender"):
        request_reset(client, "bob@example.com")
    db.expire_all()
    token_row = latest_token(db, user.id)
    assert token_row is not None
    # The raw token isn't stored; simulate it by inserting a known token.
    raw = "known-raw-token-for-reuse-test"
    token_row.token_hash = _hash_token(raw)
    db.commit()

    r1 = do_reset(client, raw)
    assert r1.status_code == 200
    r2 = do_reset(client, raw)
    assert r2.status_code == 400
    assert r2.json()["detail"] == INVALID_LINK


def test_expired_token_is_rejected(client, db, make_user) -> None:
    user = make_user(email="carol@example.com")
    raw = "expired-token-abc123"
    expired = PasswordResetToken(
        user_id=user.id,
        token_hash=_hash_token(raw),
        expires_at=datetime.now(UTC) - timedelta(minutes=1),
    )
    db.add(expired)
    db.commit()

    r = do_reset(client, raw)
    assert r.status_code == 400
    assert r.json()["detail"] == INVALID_LINK


def test_tampered_token_is_rejected(client, make_user) -> None:
    make_user(email="dave@example.com")
    with patch("app.api.routes.auth.get_email_sender"):
        request_reset(client, "dave@example.com")
    r = do_reset(client, "completely-wrong-token-value")
    assert r.status_code == 400
    assert r.json()["detail"] == INVALID_LINK


# ---------------------------------------------------------------------------
# second request voids first token


def test_second_request_invalidates_first(client, db, make_user) -> None:
    user = make_user(email="eve@example.com")
    raw1 = "first-token-eve"
    t1 = PasswordResetToken(
        user_id=user.id,
        token_hash=_hash_token(raw1),
        expires_at=datetime.now(UTC) + timedelta(minutes=30),
    )
    db.add(t1)
    db.commit()

    # Second request should delete the first token.
    with patch("app.api.routes.auth.get_email_sender"):
        request_reset(client, "eve@example.com")

    db.expire_all()
    # The first token hash no longer exists.
    gone = db.scalar(
        select(PasswordResetToken).where(PasswordResetToken.token_hash == _hash_token(raw1))
    )
    assert gone is None


# ---------------------------------------------------------------------------
# concurrent double-use: SELECT FOR UPDATE ensures only one succeeds


def test_concurrent_reset_only_one_succeeds(client, db, make_user) -> None:
    user = make_user(email="frank@example.com")
    raw = "concurrent-token-frank"
    token_row = PasswordResetToken(
        user_id=user.id,
        token_hash=_hash_token(raw),
        expires_at=datetime.now(UTC) + timedelta(minutes=30),
    )
    db.add(token_row)
    db.commit()

    results: list[int] = []

    def try_reset():
        from fastapi.testclient import TestClient
        from app.main import app
        c = TestClient(app, base_url="https://testserver")
        r = do_reset(c, raw)
        results.append(r.status_code)

    threads = [threading.Thread(target=try_reset) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sorted(results) == [200, 400]


# ---------------------------------------------------------------------------
# session revocation


def test_all_refresh_tokens_revoked_after_reset(client, db, make_user) -> None:
    user = make_user(email="grace@example.com")
    # Sign in twice to create two refresh tokens.
    from tests.conftest import new_client as _  # noqa: F401
    for _ in range(2):
        login(client, "grace@example.com")

    db.expire_all()
    tokens_before = db.scalars(select(RefreshToken).where(RefreshToken.user_id == user.id)).all()
    assert len(tokens_before) >= 1

    raw = "grace-reset-token"
    token_row = PasswordResetToken(
        user_id=user.id,
        token_hash=_hash_token(raw),
        expires_at=datetime.now(UTC) + timedelta(minutes=30),
    )
    db.add(token_row)
    db.commit()

    do_reset(client, raw)

    db.expire_all()
    tokens_after = db.scalars(select(RefreshToken).where(RefreshToken.user_id == user.id)).all()
    assert tokens_after == []


# ---------------------------------------------------------------------------
# per-email rate limit


def test_per_email_rate_limit_no_extra_email(client, db, make_user) -> None:
    user = make_user(email="hank@example.com")
    send_calls: list[int] = []

    class CountingSender:
        def send(self, **kwargs) -> None:
            send_calls.append(1)

    with patch("app.api.routes.auth.get_email_sender", return_value=CountingSender()):
        for _ in range(_MAX_TOKENS_PER_HOUR + 1):
            r = request_reset(client, "hank@example.com")
            assert r.status_code == 200  # always 200

    # Only _MAX_TOKENS_PER_HOUR emails should actually be sent.
    assert len(send_calls) == _MAX_TOKENS_PER_HOUR


# ---------------------------------------------------------------------------
# audit log


def test_audit_log_on_request_and_reset(client, db, make_user) -> None:
    user = make_user(email="iris@example.com")
    with patch("app.api.routes.auth.get_email_sender"):
        request_reset(client, "iris@example.com")

    db.expire_all()
    requested = db.scalars(
        select(AuditLog).where(
            AuditLog.user_id == user.id,
            AuditLog.action == audit_service.ACCOUNT_PASSWORD_RESET_REQUESTED,
        )
    ).all()
    assert len(requested) == 1

    raw = "iris-reset-token"
    token_row = PasswordResetToken(
        user_id=user.id,
        token_hash=_hash_token(raw),
        expires_at=datetime.now(UTC) + timedelta(minutes=30),
    )
    db.add(token_row)
    db.commit()

    do_reset(client, raw)

    db.expire_all()
    completed = db.scalars(
        select(AuditLog).where(
            AuditLog.user_id == user.id,
            AuditLog.action == audit_service.ACCOUNT_PASSWORD_RESET_COMPLETED,
        )
    ).all()
    assert len(completed) == 1
    # Tokens and passwords must never appear in audit meta.
    for entry in db.scalars(select(AuditLog).where(AuditLog.user_id == user.id)):
        assert entry.meta is None or "token" not in str(entry.meta).lower()
        assert entry.meta is None or "password" not in str(entry.meta).lower()


# ---------------------------------------------------------------------------
# no audit entry for unknown email


def test_no_audit_entry_for_unknown_email(client, db) -> None:
    request_reset(client, "nobody@example.com")
    db.expire_all()
    entries = db.scalars(
        select(AuditLog).where(AuditLog.action == audit_service.ACCOUNT_PASSWORD_RESET_REQUESTED)
    ).all()
    assert entries == []


# ---------------------------------------------------------------------------
# validation


def test_weak_password_rejected(client, db, make_user) -> None:
    user = make_user(email="jane@example.com")
    raw = "jane-token-weak"
    token_row = PasswordResetToken(
        user_id=user.id,
        token_hash=_hash_token(raw),
        expires_at=datetime.now(UTC) + timedelta(minutes=30),
    )
    db.add(token_row)
    db.commit()

    r = do_reset(client, raw, password="short1")
    assert r.status_code == 422
