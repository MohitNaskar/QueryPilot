"""The /auth endpoints, against real PostgreSQL."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from app.api.rate_limit import limiter
from app.auth.tokens import hash_refresh_token
from app.models.app import AuditLog, RefreshToken, User
from tests.auth.conftest import PASSWORD, login

SIGNUP = {
    "name": "New Person",
    "email": "New.Person@Example.com ",
    "password": "Str0ng-password",
    "reason": "I need to build the weekly sales report.",
}


def refresh_hashes(db, user_id: int) -> list[str]:
    db.expire_all()
    return list(db.scalars(select(RefreshToken.token_hash).where(RefreshToken.user_id == user_id)))


# --------------------------------------------------------------------------- signup


def test_signup_creates_a_pending_account(client, db) -> None:
    response = client.post("/auth/signup", json=SIGNUP)
    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"id", "name", "email", "status"}
    assert body["email"] == "new.person@example.com" and body["status"] == "pending"

    user = db.get(User, body["id"])
    assert user.role is None and user.status == "pending"
    assert user.password_hash.startswith("$argon2id$") and "Str0ng-password" not in user.password_hash
    entry = db.scalars(select(AuditLog)).one()
    assert (entry.action, entry.user_id, entry.user_name, entry.target_id, entry.target_name) == (
        "account.signup", user.id, "New Person", None, None,
    )


def test_signup_cannot_choose_a_role_or_status(client) -> None:
    assert client.post("/auth/signup", json={**SIGNUP, "role": "admin"}).status_code == 422
    assert client.post("/auth/signup", json={**SIGNUP, "status": "active"}).status_code == 422


def test_signup_duplicate_email_is_409(client, make_user) -> None:
    make_user(email="taken@example.com")
    for email in ("taken@example.com", "TAKEN@example.com"):
        response = client.post("/auth/signup", json={**SIGNUP, "email": email})
        assert response.status_code == 409
        assert response.json()["detail"] == "An account with this email already exists."


@pytest.mark.parametrize(
    "change",
    [
        {"password": "short1"},  # too short
        {"password": "onlyletterspassword"},  # no digit
        {"password": "1234567890123"},  # no letter
        {"password": "a1" * 70},  # too long
        {"reason": ""},
        {"reason": "too short"},
        {"reason": "r" * 501},
        {"email": "not-an-email"},
        {"email": "a@b"},
        {"name": "A"},
        {"name": "n" * 101},
    ],
)
def test_signup_validation(client, change) -> None:
    assert client.post("/auth/signup", json={**SIGNUP, **change}).status_code == 422


def test_signup_missing_fields(client) -> None:
    for field in SIGNUP:
        body = {k: v for k, v in SIGNUP.items() if k != field}
        assert client.post("/auth/signup", json=body).status_code == 422


# --------------------------------------------------------------------------- login


def test_login_sets_both_cookies(client, make_user, db) -> None:
    user = make_user(email="ann@example.com", role="analyst")
    response = login(client, "ann@example.com")
    assert response.status_code == 200
    assert response.json() == {"id": user.id, "name": user.name, "email": "ann@example.com", "role": "analyst", "status": "active"}
    assert "password" not in response.text and "hash" not in response.text.lower()
    assert client.cookies.get("access_token") and client.cookies.get("refresh_token")
    cookies = [h for h in response.headers.get_list("set-cookie")]
    assert len(cookies) == 2 and all("HttpOnly" in c for c in cookies)
    assert any(c.startswith("refresh_token=") and "Path=/auth/refresh" in c for c in cookies)
    # Only the hash of the refresh token is stored.
    stored = refresh_hashes(db, user.id)
    assert stored == [hash_refresh_token(client.cookies.get("refresh_token"))]
    assert client.cookies.get("refresh_token") not in stored


def test_login_email_is_case_insensitive(client, make_user) -> None:
    make_user(email="ann@example.com")
    assert login(client, "  ANN@Example.com ").status_code == 200


def test_wrong_password_and_unknown_email_look_identical(client, make_user) -> None:
    make_user(email="ann@example.com")
    wrong = login(client, "ann@example.com", "Wrong-password-1")
    unknown = login(client, "nobody@example.com", PASSWORD)
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"detail": "Incorrect email or password."}
    assert not wrong.headers.get_list("set-cookie") and not unknown.headers.get_list("set-cookie")


def test_pending_account_is_refused_after_correct_password(client, make_user) -> None:
    make_user(email="p@example.com", status="pending")
    response = login(client, "p@example.com")
    assert response.status_code == 403
    assert response.json() == {"detail": "Your account is awaiting admin approval."}
    assert not client.cookies
    # A wrong password for the same account must not reveal that it exists or its state.
    assert login(client, "p@example.com", "Wrong-password-1").json() == {"detail": "Incorrect email or password."}


def test_rejected_account_gets_the_reason(client, make_user) -> None:
    make_user(email="r@example.com", status="rejected", rejection_reason="Please ask your manager first.")
    response = login(client, "r@example.com")
    assert response.status_code == 403
    assert response.json() == {
        "detail": "Your access request was not approved.",
        "rejection_reason": "Please ask your manager first.",
    }
    assert not client.cookies


def test_rejected_account_without_a_reason(client, make_user) -> None:
    make_user(email="r@example.com", status="rejected")
    assert login(client, "r@example.com").json() == {"detail": "Your access request was not approved."}


def test_deactivated_account_is_refused(client, make_user) -> None:
    make_user(email="d@example.com", status="deactivated")
    response = login(client, "d@example.com")
    assert response.status_code == 403
    assert response.json() == {"detail": "Your account has been deactivated."}
    assert not client.cookies


def test_login_removes_expired_refresh_tokens(client, make_user, db) -> None:
    user = make_user(email="ann@example.com")
    db.add(RefreshToken(user_id=user.id, token_hash="old", expires_at=datetime.now(UTC) - timedelta(days=1)))
    db.commit()
    assert login(client, "ann@example.com").status_code == 200
    assert "old" not in refresh_hashes(db, user.id)


def test_login_validation(client) -> None:
    assert client.post("/auth/login", json={"email": "a@example.com"}).status_code == 422
    assert client.post("/auth/login", json={"email": "a@example.com", "password": ""}).status_code == 422
    assert client.post("/auth/login", json={"email": "a@example.com", "password": "p" * 5000}).status_code == 422


# --------------------------------------------------------------------------- refresh


def test_refresh_rotates_the_token(client, make_user, db) -> None:
    user = make_user(email="ann@example.com")
    login(client, "ann@example.com")
    old_raw = client.cookies.get("refresh_token")

    response = client.post("/auth/refresh")
    assert response.status_code == 200
    assert response.json()["email"] == "ann@example.com"
    assert len(response.headers.get_list("set-cookie")) == 2
    new_raw = client.cookies.get("refresh_token")
    assert new_raw and new_raw != old_raw
    assert refresh_hashes(db, user.id) == [hash_refresh_token(new_raw)]


def test_refresh_without_a_cookie_is_401(client) -> None:
    assert client.post("/auth/refresh").status_code == 401


def test_used_or_unknown_refresh_token_is_401(client, make_user, new_client) -> None:
    make_user(email="ann@example.com")
    login(client, "ann@example.com")
    stolen = client.cookies.get("refresh_token")
    assert client.post("/auth/refresh").status_code == 200  # the legitimate use

    replay = new_client()
    replay.cookies.set("refresh_token", stolen, path="/auth/refresh")
    assert replay.post("/auth/refresh").status_code == 401  # the old token no longer works

    unknown = new_client()
    unknown.cookies.set("refresh_token", "never-issued", path="/auth/refresh")
    assert unknown.post("/auth/refresh").status_code == 401


def test_expired_refresh_token_is_401(client, make_user, db) -> None:
    user = make_user(email="ann@example.com")
    login(client, "ann@example.com")
    db.execute(RefreshToken.__table__.update().values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    db.commit()
    assert client.post("/auth/refresh").status_code == 401
    assert refresh_hashes(db, user.id) == []


def test_refresh_after_deactivation_is_403(client, make_user, db) -> None:
    user = make_user(email="ann@example.com")
    login(client, "ann@example.com")
    user.status = "deactivated"
    db.commit()
    response = client.post("/auth/refresh")
    assert response.status_code == 403
    assert refresh_hashes(db, user.id) == []  # the token is spent either way


# --------------------------------------------------------------------------- logout


def test_logout_clears_cookies_and_tokens(client, make_user, db, new_client) -> None:
    user = make_user(email="ann@example.com")
    login(client, "ann@example.com")
    other_device = new_client()
    login(other_device, "ann@example.com")
    assert len(refresh_hashes(db, user.id)) == 2
    raw = client.cookies.get("refresh_token")

    response = client.post("/auth/logout")
    assert response.status_code == 204
    cookies = response.headers.get_list("set-cookie")
    assert len(cookies) == 2 and all("Max-Age=0" in c for c in cookies)
    assert refresh_hashes(db, user.id) == []  # every device is signed out

    replay = new_client()
    replay.cookies.set("refresh_token", raw, path="/auth/refresh")
    assert replay.post("/auth/refresh").status_code == 401
    assert client.post("/auth/refresh").status_code == 401


def test_logout_requires_a_session(client) -> None:
    assert client.post("/auth/logout").status_code == 401


# --------------------------------------------------------------------------- me


def test_me_returns_the_current_user(client, make_user) -> None:
    user = make_user(email="ann@example.com", role="reviewer")
    login(client, "ann@example.com")
    response = client.get("/auth/me")
    assert response.status_code == 200
    assert response.json() == {"id": user.id, "name": user.name, "email": "ann@example.com", "role": "reviewer", "status": "active"}


def test_me_without_a_cookie_is_401(client) -> None:
    assert client.get("/auth/me").status_code == 401


def test_me_with_a_bad_cookie_is_401(client) -> None:
    client.cookies.set("access_token", "not-a-token")
    assert client.get("/auth/me").status_code == 401


def test_deactivation_takes_effect_immediately(client, make_user, db) -> None:
    user = make_user(email="ann@example.com")
    login(client, "ann@example.com")
    user.status = "deactivated"
    db.commit()
    assert client.get("/auth/me").status_code == 403  # the access token itself is still valid


def test_role_change_takes_effect_immediately(client, make_user, db) -> None:
    user = make_user(email="ann@example.com", role="admin")
    login(client, "ann@example.com")
    assert client.get("/admin/users").status_code == 200
    user.role = "analyst"
    db.commit()
    assert client.get("/admin/users").status_code == 403  # the token still says admin; the database wins


# --------------------------------------------------------------------------- change password


def test_change_password(client, make_user, db, new_client) -> None:
    user = make_user(email="ann@example.com")
    login(client, "ann@example.com")
    other_device = new_client()
    login(other_device, "ann@example.com")
    old_hashes = set(refresh_hashes(db, user.id))
    assert len(old_hashes) == 2
    old_password_hash = db.get(User, user.id).password_hash

    response = client.post("/auth/change-password", json={"current_password": PASSWORD, "new_password": "Brand-new-pass-1"})
    assert response.status_code == 200
    assert response.json() == {"message": "Password changed."}

    db.expire_all()
    assert db.get(User, user.id).password_hash != old_password_hash
    remaining = set(refresh_hashes(db, user.id))
    assert not (remaining & old_hashes)  # every old refresh token is gone
    assert len(remaining) == 1  # this device got a fresh session
    assert other_device.post("/auth/refresh").status_code == 401  # other devices must sign in again
    assert client.post("/auth/refresh").status_code == 200

    fresh = new_client()
    assert login(fresh, "ann@example.com", PASSWORD).status_code == 401
    assert login(fresh, "ann@example.com", "Brand-new-pass-1").status_code == 200

    entry = db.scalars(select(AuditLog).where(AuditLog.action == "account.password_changed")).one()
    assert entry.user_id == user.id and "Brand-new-pass-1" not in str(entry.detail)


def test_change_password_with_wrong_current_password(client, make_user, db) -> None:
    user = make_user(email="ann@example.com")
    login(client, "ann@example.com")
    before = refresh_hashes(db, user.id)
    response = client.post("/auth/change-password", json={"current_password": "Wrong-password-1", "new_password": "Brand-new-pass-1"})
    assert response.status_code == 400
    assert response.json() == {"detail": "Current password is incorrect."}
    assert refresh_hashes(db, user.id) == before
    assert db.scalar(select(func.count()).select_from(AuditLog)) == 0


def test_change_password_validates_the_new_password(client, make_user) -> None:
    make_user(email="ann@example.com")
    login(client, "ann@example.com")
    for weak in ("short1", "noDigitsInHere", "1234567890123"):
        response = client.post("/auth/change-password", json={"current_password": PASSWORD, "new_password": weak})
        assert response.status_code == 422


def test_change_password_needs_a_session(client) -> None:
    response = client.post("/auth/change-password", json={"current_password": PASSWORD, "new_password": "Brand-new-pass-1"})
    assert response.status_code == 401


# --------------------------------------------------------------------------- rate limiting and origin


def test_login_is_rate_limited(client, make_user) -> None:
    make_user(email="ann@example.com")
    limiter.enabled = True
    limiter.reset()
    codes = [login(client, "ann@example.com", "Wrong-password-1").status_code for _ in range(12)]
    assert codes[:10] == [401] * 10
    assert codes[10:] == [429, 429]


def test_signup_is_rate_limited(client) -> None:
    limiter.enabled = True
    limiter.reset()
    codes = [client.post("/auth/signup", json={**SIGNUP, "email": f"p{i}@example.com"}).status_code for i in range(7)]
    assert codes[:5] == [201] * 5
    assert codes[5:] == [429, 429]


def test_foreign_origin_is_refused_for_state_changes(client, make_user) -> None:
    make_user(email="ann@example.com")
    evil = client.post("/auth/login", json={"email": "ann@example.com", "password": PASSWORD}, headers={"Origin": "https://evil.example"})
    assert evil.status_code == 403
    ok = client.post("/auth/login", json={"email": "ann@example.com", "password": PASSWORD}, headers={"Origin": "http://localhost:5173"})
    assert ok.status_code == 200
    assert client.get("/auth/me", headers={"Origin": "https://evil.example"}).status_code == 200  # reads are not state changes


def test_cors_allows_credentials_for_the_frontend_only(client) -> None:
    ok = client.options(
        "/auth/login",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"},
    )
    assert ok.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert ok.headers["access-control-allow-credentials"] == "true"
    other = client.options(
        "/auth/login",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in other.headers
