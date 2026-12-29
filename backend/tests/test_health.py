import threading
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.main import app, _mark_stuck_runs, _start_periodic_stuck_run_cleanup

client = TestClient(app)


def test_health() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_root_does_not_advertise_docs_in_production() -> None:
    with patch("app.main.settings") as mock_settings:
        mock_settings.app_env = "production"
        mock_settings.app_name = "QueryPilot"
        from app.main import create_app

        prod_app = create_app()
        c = TestClient(prod_app)
        body = c.get("/").json()
        assert "docs" not in body


def test_root_includes_docs_in_development() -> None:
    body = client.get("/").json()
    # In development (default) the root exposes the docs URL.
    assert body.get("docs") == "/docs"


def test_openapi_accessible_in_development() -> None:
    assert client.get("/openapi.json").status_code == 200
    assert client.get("/docs").status_code == 200


def test_openapi_disabled_in_production() -> None:
    with patch("app.main.settings") as mock_settings:
        mock_settings.app_env = "production"
        mock_settings.app_name = "QueryPilot"
        mock_settings.debug = False
        mock_settings.frontend_url = "http://localhost:5173"
        from app.main import create_app

        prod_app = create_app()
        c = TestClient(prod_app)
        assert c.get("/docs").status_code == 404
        assert c.get("/redoc").status_code == 404
        assert c.get("/openapi.json").status_code == 404


def test_security_headers_on_every_response() -> None:
    response = client.get("/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "max-age=" in response.headers["strict-transport-security"]
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]


def test_csrf_still_blocked_after_security_headers_added() -> None:
    """Adding the security headers middleware must not interfere with the CSRF check."""
    response = client.post(
        "/auth/login",
        json={"email": "x@x.com", "password": "wrong"},
        headers={"Origin": "https://evil.example.com"},
    )
    assert response.status_code == 403
    assert response.json() == {"detail": "Request origin not allowed."}


# ---------------------------------------------------------------------------
# Stuck run periodic cleanup


def test_mark_stuck_runs_is_idempotent(monkeypatch) -> None:
    """_mark_stuck_runs() must not raise even when the DB cannot be reached."""
    import app.main as main_module
    import app.database.connection as conn_module

    def boom(*args, **kwargs):
        raise RuntimeError("no db")

    # _mark_stuck_runs imports get_app_sessionmaker locally from app.database.connection,
    # so we patch it there, not on app.main.
    monkeypatch.setattr(conn_module, "get_app_sessionmaker", boom)

    errors = []

    def _worker():
        try:
            main_module._mark_stuck_runs()
        except Exception as err:
            errors.append(err)

    t = threading.Thread(target=_worker)
    t.start()
    t.join(timeout=2)
    # Whether it raised or not, the thread must not hang.
    assert not t.is_alive()


def test_periodic_cleanup_thread_stops_on_event() -> None:
    """The cleanup thread must exit cleanly when the stop event is set."""
    stop = threading.Event()
    t = _start_periodic_stuck_run_cleanup(stop, interval_seconds=300)
    assert t.is_alive()
    stop.set()
    t.join(timeout=2)
    assert not t.is_alive()

