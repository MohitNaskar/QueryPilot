"""Production smoke test for QueryPilot.

Reads credentials from environment variables — never hard-coded.

Required env vars:
    SMOKE_BASE_URL   e.g. https://querypilot-api-fbml.onrender.com
    SMOKE_EMAIL      a valid test-account email
    SMOKE_PASSWORD   that account's password   (never printed or logged)

Optional:
    SMOKE_QUESTION   the SQL question to ask (defaults to a safe count query)
    SMOKE_TIMEOUT    per-step HTTP timeout in seconds (default 30)
    SMOKE_POLL_SECS  polling interval while run is 'running' (default 3)
    SMOKE_MAX_POLLS  max number of polling attempts before giving up (default 20)

Exit codes:
    0 — all checks passed
    1 — a check failed or the script could not complete
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
import urllib.error
from http.cookiejar import CookieJar

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

BASE = os.environ.get("SMOKE_BASE_URL", "").rstrip("/")
EMAIL = os.environ.get("SMOKE_EMAIL", "")
PASSWORD = os.environ.get("SMOKE_PASSWORD", "")
QUESTION = os.environ.get("SMOKE_QUESTION", "How many orders are in the database?")
TIMEOUT = int(os.environ.get("SMOKE_TIMEOUT", "30"))
POLL_SECS = float(os.environ.get("SMOKE_POLL_SECS", "3"))
MAX_POLLS = int(os.environ.get("SMOKE_MAX_POLLS", "20"))

REQUIRED_SECURITY_HEADERS = {
    "strict-transport-security",
    "x-content-type-options",
    "x-frame-options",
    "referrer-policy",
}


# ---------------------------------------------------------------------------
# HTTP helpers (stdlib only — no requests/httpx required)
# ---------------------------------------------------------------------------

_jar = CookieJar()
_opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(_jar))


def _request(method: str, path: str, body: dict | None = None) -> tuple[int, dict, dict]:
    """Return (status, headers_dict_lowercase, json_body)."""
    url = BASE + path
    data = json.dumps(body).encode() if body is not None else None
    headers: dict[str, str] = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with _opener.open(req, timeout=TIMEOUT) as resp:
            raw = resp.read()
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            parsed = json.loads(raw) if raw else {}
            return resp.status, resp_headers, parsed
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        resp_headers = {k.lower(): v for k, v in exc.headers.items()}
        try:
            parsed = json.loads(raw)
        except Exception:
            parsed = {"_raw": raw.decode(errors="replace")}
        return exc.code, resp_headers, parsed


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------

PASS = "[PASS]"
FAIL = "[FAIL]"
INFO = "[INFO]"

_failures: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> bool:
    if condition:
        print(f"  {PASS} {label}")
    else:
        msg = f"  {FAIL} {label}" + (f": {detail}" if detail else "")
        print(msg)
        _failures.append(label)
    return condition


def step(label: str) -> None:
    print(f"\n{label}")


# ---------------------------------------------------------------------------
# Smoke steps
# ---------------------------------------------------------------------------

def check_prerequisites() -> None:
    step("0. Prerequisites")
    if not check("SMOKE_BASE_URL set", bool(BASE), "set SMOKE_BASE_URL"):
        sys.exit(1)
    if not check("SMOKE_EMAIL set", bool(EMAIL), "set SMOKE_EMAIL"):
        sys.exit(1)
    if not check("SMOKE_PASSWORD set", bool(PASSWORD), "set SMOKE_PASSWORD"):
        sys.exit(1)


def check_health() -> None:
    step("1. Health")
    status, headers, body = _request("GET", "/health")
    check("GET /health → 200", status == 200, f"got {status}")
    check("status == healthy", body.get("status") == "healthy", f"body={body}")
    check_security_headers(headers, "/health")


def check_docs_disabled() -> None:
    step("2. OpenAPI docs disabled in production")
    for path in ("/docs", "/redoc", "/openapi.json"):
        status, _, _ = _request("GET", path)
        check(f"GET {path} → 404", status == 404, f"got {status}")


def check_security_headers(headers: dict, context: str = "") -> None:
    for h in REQUIRED_SECURITY_HEADERS:
        check(f"Header {h} present{' (' + context + ')' if context else ''}", h in headers, f"missing on {context}")
    xfo = headers.get("x-frame-options", "")
    check("X-Frame-Options is DENY", xfo.upper() == "DENY", f"got '{xfo}'")


def login() -> bool:
    step("3. Login")
    status, headers, body = _request("POST", "/auth/login", {"email": EMAIL, "password": PASSWORD})
    ok = check("POST /auth/login → 200", status == 200, f"got {status}")
    if ok:
        check("response has user object", "id" in body or "email" in body, f"keys={list(body.keys())}")
    return ok


def check_me() -> None:
    step("4. /auth/me (session cookie)")
    status, _, body = _request("GET", "/auth/me")
    check("GET /auth/me → 200", status == 200, f"got {status}")
    if status == 200:
        check("email matches", body.get("email") == EMAIL, f"got '{body.get('email')}'")


def ask_question() -> str | None:
    step(f"5. Ask a question: '{QUESTION}'")
    status, _, body = _request("POST", "/query/ask", {"question": QUESTION})
    ok = check("POST /query/ask → 200 or 202", status in (200, 202), f"got {status}")
    if not ok:
        return None
    run_id = body.get("run_id") or body.get("id")
    check("response has run_id", bool(run_id), f"body keys={list(body.keys())}")
    print(f"  {INFO} run_id = {run_id}")
    return run_id


def poll_until_done(run_id: str) -> dict | None:
    step("6. Poll until run completes")
    for attempt in range(1, MAX_POLLS + 1):
        status, _, body = _request("GET", f"/query/{run_id}")
        run_status = body.get("status", "?")
        print(f"  {INFO} poll {attempt}/{MAX_POLLS}: status={run_status}")
        if run_status not in ("running", "pending"):
            check("run reached terminal state", run_status in ("done", "completed", "failed", "awaiting_approval"),
                  f"status={run_status}")
            if run_status in ("done", "completed"):
                check("response has trail or answer", bool(body.get("trail") or body.get("answer")),
                      "no trail/answer in response")
            return body
        time.sleep(POLL_SECS)
    check("run completed within polling budget", False, f"still '{run_status}' after {MAX_POLLS} polls")
    return None


def logout() -> None:
    step("7. Logout")
    status, _, _ = _request("POST", "/auth/logout")
    check("POST /auth/logout → 200 or 204", status in (200, 204), f"got {status}")
    # After logout, /auth/me should 401
    status2, _, _ = _request("GET", "/auth/me")
    check("GET /auth/me after logout → 401", status2 == 401, f"got {status2}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    print("=" * 60)
    print(f"QueryPilot Smoke Test  →  {BASE}")
    print("=" * 60)

    check_prerequisites()
    check_health()
    check_docs_disabled()

    if not login():
        print(f"\n{FAIL} Login failed — skipping authenticated checks.")
        _failures.append("login")
    else:
        check_me()
        run_id = ask_question()
        if run_id:
            poll_until_done(run_id)
        logout()

    print("\n" + "=" * 60)
    if _failures:
        print(f"RESULT: FAILED  ({len(_failures)} check(s) failed)")
        for f in _failures:
            print(f"  - {f}")
        sys.exit(1)
    else:
        print("RESULT: ALL CHECKS PASSED")
        sys.exit(0)


if __name__ == "__main__":
    main()
