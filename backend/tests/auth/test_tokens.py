from datetime import UTC, datetime, timedelta

import jwt
import pytest
from pydantic import SecretStr
from starlette.responses import Response

from app.auth import tokens
from app.core.config import settings
from app.models.app import User
from tests.auth.conftest import TEST_SECRET


def a_user(**overrides) -> User:
    values = {"id": 7, "name": "Ann", "email": "ann@example.com", "role": "reviewer", "status": "active"}
    return User(**{**values, **overrides})


def test_access_token_payload() -> None:
    payload = tokens.decode_access_token(tokens.create_access_token(a_user()))
    assert payload["sub"] == "7"
    assert payload["role"] == "reviewer"
    assert payload["status"] == "active"
    assert payload["type"] == "access"
    assert payload["exp"] - payload["iat"] == settings.access_token_expire_minutes * 60


def test_expired_token_raises() -> None:
    past = datetime.now(UTC) - timedelta(hours=1)
    expired = jwt.encode(
        {"sub": "7", "type": "access", "iat": past, "exp": past + timedelta(minutes=30)}, TEST_SECRET, algorithm="HS256"
    )
    with pytest.raises(jwt.ExpiredSignatureError):
        tokens.decode_access_token(expired)


def test_tampered_token_raises() -> None:
    token = tokens.create_access_token(a_user())
    header, payload, signature = token.split(".")
    forged = jwt.encode({"sub": "1", "role": "admin", "type": "access", "iat": 1, "exp": 9999999999}, "other-key" * 5, algorithm="HS256")
    for bad in (f"{header}.{payload}.{signature[:-2]}xx", forged, forged.rsplit(".", 1)[0] + "." + signature, "garbage"):
        with pytest.raises(jwt.InvalidTokenError):
            tokens.decode_access_token(bad)


def test_unsigned_token_is_rejected() -> None:
    unsigned = jwt.encode({"sub": "1", "type": "access", "iat": 1, "exp": 9999999999}, key=None, algorithm="none")
    with pytest.raises(jwt.InvalidTokenError):
        tokens.decode_access_token(unsigned)


def test_token_of_another_type_is_rejected() -> None:
    now = datetime.now(UTC)
    other = jwt.encode({"sub": "7", "type": "refresh", "iat": now, "exp": now + timedelta(minutes=5)}, TEST_SECRET, algorithm="HS256")
    with pytest.raises(jwt.InvalidTokenError):
        tokens.decode_access_token(other)


def test_short_or_missing_secret_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "secret_key", SecretStr("short"))
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        tokens.create_access_token(a_user())


def test_refresh_token_returns_raw_and_a_different_hash() -> None:
    raw, hashed = tokens.create_refresh_token()
    assert raw != hashed
    assert hashed == tokens.hash_refresh_token(raw)
    assert len(hashed) == 64 and raw not in hashed
    assert tokens.create_refresh_token()[0] != raw


def set_cookie_headers(response: Response) -> list[str]:
    return [v.decode() for k, v in response.raw_headers if k == b"set-cookie"]


def cookies_for(env: str, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    monkeypatch.setattr(settings, "app_env", env)
    response = Response()
    tokens.set_access_cookie(response, "access-value")
    tokens.set_refresh_cookie(response, "refresh-value")
    return {h.split("=", 1)[0]: h for h in set_cookie_headers(response)}


def test_production_cookies_are_secure_and_cross_site(monkeypatch: pytest.MonkeyPatch) -> None:
    cookies = cookies_for("production", monkeypatch)
    for header in cookies.values():
        assert "HttpOnly" in header and "Secure" in header and "SameSite=none" in header
    assert "Max-Age=1800" in cookies["access_token"] and "Path=/;" in cookies["access_token"] + ";"
    assert "Max-Age=604800" in cookies["refresh_token"] and "Path=/auth/refresh" in cookies["refresh_token"]


def test_development_cookies_work_on_plain_http(monkeypatch: pytest.MonkeyPatch) -> None:
    for header in cookies_for("development", monkeypatch).values():
        assert "HttpOnly" in header and "SameSite=lax" in header and "Secure" not in header


def test_clearing_cookies_expires_both_on_their_own_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "app_env", "production")
    response = Response()
    tokens.clear_auth_cookies(response)
    headers = set_cookie_headers(response)
    assert len(headers) == 2
    assert all("Max-Age=0" in h for h in headers)
    assert any("Path=/auth/refresh" in h for h in headers) and any("Path=/;" in h + ";" for h in headers)
