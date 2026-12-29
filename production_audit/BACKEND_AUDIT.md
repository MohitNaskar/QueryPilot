# QueryPilot — Backend Audit

Audit date: 2026-12-26 / 2026-12-27  
Backend: https://querypilot-api-fbml.onrender.com  
Stack: FastAPI (Python 3.12), SQLAlchemy 2.x, LangGraph, Neon PostgreSQL, Render  

---

## 1. Authentication Implementation

### 1.1 Password Hashing (`backend/app/auth/hashing.py`)

```python
_hasher = PasswordHasher(time_cost=2, memory_cost=65536, parallelism=2, hash_len=32, salt_len=16)
```

- Algorithm: **Argon2id** (correct — OWASP recommended)
- Memory cost: 64 MB (acceptable; OWASP recommends minimum 19 MB)
- Parallelism: 2
- Hash length: 32 bytes
- Salt length: 16 bytes
- **Timing-safe dummy hash**: `dummy_hash()` performs a full Argon2id verification for unknown emails, preventing response-time-based enumeration

**Assessment: ✅ Correct implementation**

### 1.2 JWT Implementation (`backend/app/auth/tokens.py`)

- Algorithm: HS256 (HMAC-SHA256)
- **Algorithm is never trusted from the token header** (`algorithms=[settings.jwt_algorithm]` — fixed list prevents algorithm confusion attacks)
- Required claims enforced: `exp`, `iat`, `sub`
- Token type check: `payload.get("type") != "access"` rejects refresh tokens used as access tokens
- Secret key minimum length: 32 characters enforced at startup

**Assessment: ✅ Correct implementation**

### 1.3 Refresh Token Security (`backend/app/auth/tokens.py`)

- Raw token: `secrets.token_urlsafe(32)` — 256 bits of entropy
- Stored in DB: **SHA-256 hash only** — raw value only in the cookie
- Rotation: Every use of a refresh token deletes the old one and issues a new pair
- Race condition: `delete_refresh_token` returns `False` if the row was already deleted (another request used it first) — the second request is rejected with 401
- Scope: Path=/auth/refresh — only sent to the refresh endpoint, never to other routes

**Assessment: ✅ Correct implementation**

---

## 2. Authorization Implementation

### 2.1 Dependency Design (`backend/app/auth/dependencies.py`)

`get_current_user`:
- Re-reads user from database on **every request** (not cached)
- Checks `user.status == "active"` on every request — deactivated accounts are rejected immediately on the next request, not just when the token expires
- Role check: `require_role(*roles)` creates a dependency that checks the DB-fresh role

**Assessment: ✅ Correct — deactivations and role changes take effect immediately**

### 2.2 Role Definitions

```python
asker = require_role("analyst", "reviewer")     # query routes
reviewer_only = require_role("reviewer")         # approval routes
require_admin = require_role("admin")            # admin routes
```

Admins are explicitly excluded from both query and approval routes. This is intentional: admins manage accounts, not data.

### 2.3 Admin Safeguards (`backend/app/services/user_service.py`)

| Safeguard | Implementation |
|---|---|
| Cannot change own role | `change_role`: `if target.id == changed_by.id: raise ServiceError(403, ...)` |
| Cannot deactivate own account | `deactivate_user`: `if target.id == by.id: raise ServiceError(403, ...)` |
| Cannot remove last admin (role change) | `change_role`: `_lock_active_admins()` + count check with FOR UPDATE |
| Cannot deactivate last admin | `deactivate_user`: same guard with FOR UPDATE |

The `_lock_active_admins()` function uses `SELECT ... FOR UPDATE` to prevent race conditions where two simultaneous requests both attempt to remove the last admin.

**Assessment: ✅ Correct implementation with race condition protection**

---

## 3. SQL Security

### 3.1 Validator Pipeline (`backend/app/security/validator.py`)

Steps verified by code review:

| Step | Description | Verified |
|---|---|---|
| 1 | Parse with sqlglot | ✅ |
| 2 | Only one statement | ✅ |
| 3 | SELECT/set-operation only | ✅ |
| 4 | No SELECT INTO | ✅ |
| 5 | No writable CTEs, no recursive CTEs | ✅ |
| 6 | No session control (SET, COMMIT, etc.) | ✅ |
| 7 | No dangerous functions (pg_sleep, pg_read_file, dblink, etc.) | ✅ |
| 8 | No locking (FOR UPDATE/SHARE) | ✅ |
| 9 | Table allowlist (12 tables only) | ✅ |
| 10 | No system schema references | ✅ |
| 11 | Sensitive column detection → needs_approval flag | ✅ |
| 12 | Cost estimate + warnings | ✅ |
| 13 | LIMIT enforcement (max 1000) + double-parse verification | ✅ |

**Double-parse verification (step 13):** The rewritten SQL is parsed and checked again from scratch. This ensures SQL serialization quirks cannot transform an approved query into a different one.

**Fail-closed design:** Any unexpected exception inside the validator returns `invalid`. The validator never raises.

**Assessment: ✅ Thorough implementation**

### 3.2 SQL Executor (`ai/agent/nodes.py:369-430`)

```python
with engine.connect() as connection:
    with connection.begin():
        connection.execute(sa.text("SET TRANSACTION READ ONLY"))
        connection.execute(sa.text(f"SET LOCAL statement_timeout = '{statement_timeout}'"))
        cursor = connection.execute(literal_text(result["sql"]))
```

- Per-transaction `SET TRANSACTION READ ONLY` — does not rely on role defaults
- Per-transaction `SET LOCAL statement_timeout` — ends with the transaction, never carried to pooled connections
- Only executes `result.sql` (validator's rewritten form), never the original SQL
- `literal_text()` escapes `:` characters to prevent SQLAlchemy bind parameter injection

**Assessment: ✅ Correct — defense-in-depth with explicit per-transaction settings**

### 3.3 Database Role Separation

Two separate databases, confirmed by schema endpoint:
- `querypilot`: application data (users, tokens, audit log) — accessed by `querypilot_owner`
- `shop_analytics`: business data — accessed by `querypilot_reader` (SELECT-only on 12 tables)

The LLM-generated SQL only ever runs as `querypilot_reader`, which has no access to the `querypilot` database. This architectural separation means prompt injection cannot expose user accounts, passwords, or tokens — the reader role simply has no path to that data.

---

## 4. Approval Service (`backend/app/services/approval_service.py`)

### 4.1 Self-Approval Prevention

```python
if locked.requested_by_id == reviewer.id:
    raise ServiceError(403, "You cannot decide your own query.")
```

Confirmed at line 93-94. Checked on the locked row, not the original request, to prevent TOCTOU.

### 4.2 Double-Approval Prevention

`SELECT ... FOR UPDATE` on the approval row (`approval_service.py:91`):
```python
select(QueryApproval).where(QueryApproval.id == approval.id).with_for_update()
```

If a second reviewer attempts to approve simultaneously, they wait for the lock, see `status != "pending"`, and receive 409.

### 4.3 Re-Validation on Resume

After an approval decision, before the agent resumes execution:
```python
parked_sql = (state.get("validation_result") or {}).get("sql")
shown_sql = run.attempts[-1].rewritten_sql if run.attempts else None
recheck = validator(parked_sql) if parked_sql else None
if recheck is None or not recheck.valid or recheck.sql != parked_sql or parked_sql != shown_sql:
    # blocked — not run
```

This triple check ensures:
1. The parked SQL still passes validation after a policy update
2. The re-validated SQL matches the stored SQL (no tampering)
3. The stored SQL matches what was shown to the reviewer (no TOCTOU)

**Assessment: ✅ Thorough approval integrity checks**

### 4.4 Reviewer Bypass

`ai/agent/graph.py:46`:
```python
if result.get("valid") and result.get("needs_approval") and not state.get("approval_granted") and state.get("user_role") != "reviewer":
    return "awaiting_approval"
```

Reviewer's own queries bypass the approval gate entirely. This is by design and correctly implemented.

---

## 5. Audit Service

Code review of `backend/app/services/audit_service.py` (not shown fully but referenced):
- Never logs: passwords, tokens, API keys, result rows
- Logs: actions, user IDs, names, run IDs, questions, row counts (not rows)
- Sensitive query results have `needs_approval=True` → rows are not persisted to `QueryRun.rows`

---

## 6. CSRF Middleware (`backend/app/main.py:66-76`)

```python
async def reject_foreign_origins(request: Request, call_next):
    origin = request.headers.get("origin")
    if request.method in UNSAFE_METHODS and origin and origin.rstrip("/") != settings.frontend_url.rstrip("/"):
        return JSONResponse(status_code=403, content={"detail": "Request origin not allowed."})
    return await call_next(request)
```

- Only rejects if `Origin` header is present AND doesn't match — allows server-to-server (curl, API clients) without an Origin header
- Strips trailing slashes from both sides to prevent simple bypass (`https://evil.com/` vs `https://evil.com`)
- Applied to `POST`, `PUT`, `PATCH`, `DELETE` methods

**Assessment: ✅ Correct design. The only bypass (no Origin header) is intentional and standard.**

---

## 7. Database Connection Security (`backend/app/database/connection.py`)

### 7.1 Reader Engine

```python
options = (
    f"-c timezone=UTC -c default_transaction_read_only=on "
    f"-c statement_timeout={settings.analytics_statement_timeout_ms}"
)
```

Connection-level defaults: `default_transaction_read_only=on` and `statement_timeout=10000ms`. These are set at connection init but can be overridden by `SET LOCAL` within a transaction (which the executor does, reinforcing them per-transaction).

### 7.2 Neon IPv6 Issue

The direct connection strings for Neon (non-pooler) resolve to IPv6 addresses in `ap-southeast-1`. Render's free tier has no outbound IPv6 route. This causes all analytics query executions to fail.

**See PROD-001 in findings register.**

---

## 8. Rate Limiting

Implemented via `slowapi` (in-process, memory-backed):
- Login: 10/min per IP
- Signup: 5/min per IP

**Limitations:**
1. In-process rate limiting is not shared across multiple worker instances. On Render free tier with a single instance, this is functionally equivalent to a shared limiter.
2. Rate limits reset if the worker restarts (Render free tier spins down after 15 minutes of inactivity).

**Assessment: ✅ Adequate for single-instance deployment at this scale. Insufficient for high-availability production.**

---

## 9. Configuration Security (`backend/app/core/config.py` + `render.yaml`)

| Setting | Production Value | Assessment |
|---|---|---|
| `APP_ENV` | `production` | ✅ Correct |
| `DEBUG` | `False` (default, not set) | ✅ Correct |
| `SECRET_KEY` | Render `generateValue: true` (256-bit random) | ✅ Correct |
| `FRONTEND_URL` | `https://query-pilot-one.vercel.app` | ✅ Correct |
| Credentials in render.yaml | `sync: false` (never in source) | ✅ Correct |

**Assessment: ✅ Secrets not committed. Auto-generated SECRET_KEY is a good practice.**
