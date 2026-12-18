# QueryPilot — Build Log

A step-by-step record of how QueryPilot was designed and built: proposed plan, exact coding-agent prompt, and post-run fixes for each step.

---

## What is QueryPilot?

A secure, agentic Text-to-SQL data analyst for internal business use. Employees ask natural-language questions about the company's shop analytics database and receive validated read-only SQL, results, charts, and summaries — all without writing SQL themselves.

**Core safety claim:** LLM-generated SQL is never executed directly. It must pass a deterministic SQLGlot validation pipeline first, then run under a SELECT-only PostgreSQL role with statement timeouts and row limits as additional layers of defence.

**Tech stack:**
- Backend: FastAPI, SQLAlchemy 2.x, Alembic, PostgreSQL 16, psycopg 3, Argon2id, PyJWT, slowapi, SQLGlot
- AI: LangGraph, LangChain, Google Gemini (via `langchain-google-genai`)
- Frontend: React, Vite, TypeScript, Tailwind CSS
- Databases: `shop_analytics` (12 tables, analytics data) + `querypilot` (app data: users, runs, audit)

---

## Step 0 — Frontend Prototype (Pre-backend)

### Plan

Build a complete, pixel-perfect frontend on mock data before writing any backend code. This lets the UI and UX be validated in isolation, and forces every backend contract to be defined as a typed service interface before implementation begins.

The mock services implement the same `AuthService`, `QueryService`, `ProfileService`, and `AdminService` TypeScript interfaces that the real FastAPI clients will later implement. The swap point is `frontend/src/services/index.ts` — one file to change to go from mock to real.

### What was built

**Pages:** Login, Sign-up (access request → pending state), Ask (question input, finding, chart, results table, SQL, query trail, all run states), Schema explorer, History, History detail, Approvals, Audit log, Admin/Users, Profile settings, How it works, Terms, Privacy, Contact.

**Roles:**
- `analyst`: Ask, Schema, History
- `reviewer`: + Approvals, Audit log; cannot approve their own queries
- `admin`: + Users (approve/reject/role-change/deactivate); cannot change own role or deactivate last admin

**Color palette:** Pale Sage Ivory `#E5E8CE` (60% bg), Muted Forest Sage `#789575` (30% secondary), Forest Ink `#26382F` (10% accent).

**Demo accounts** all use `demo-password`. Demo controls dock at the bottom of every page.

### Prompt

Not available — this step was in an earlier session.

### Fixes / notes

No backend fixes — this step was entirely frontend.

---

## Step 1 — Database Layer

### Plan

Stand up two PostgreSQL databases with three least-privilege roles, load synthetic data, and verify all 15 test questions return the right answer when run directly against the database.

**Three roles:**
| Role | Purpose | Permissions |
|---|---|---|
| `querypilot_admin` | Bootstrap provisioning | Creates roles, DBs |
| `querypilot_owner` | Migrations and data loading | Owns both DBs |
| `querypilot_reader` | Executes all app-generated SQL | SELECT-only on 12 `shop_analytics` tables, no access to `querypilot` DB |

**Key design decisions:**
- Port `55432` (5432 and 5433 were already taken locally)
- Separate Alembic environments: `migrations/` for `shop_analytics`, `app_migrations/` for `querypilot`
- Two SQLAlchemy `Base` classes: `AnalyticsBase` and `AppBase` — they never mix
- Net revenue = `quantity × unit_price − discount − refunds` for completed orders, dated by `order_date`
- "Last quarter" = Jul–Sep 2026 vs Apr–Jun 2026

**12 `shop_analytics` tables:** customers, categories, suppliers, products, promotions, orders, order_items, payments, shipments, inventory, returns, reviews

### Prompt

Not available — this step was in an earlier session.

### Fixes applied after the agent ran

None — 93 tests passed on the first run.

**Known limitations accepted:**
- Reader can still connect to `postgres` and `template1` (acceptable for local dev; needs `pg_hba.conf` restriction in production)

---

## Step 2 — Backend Authentication

### Plan

Full account lifecycle with Argon2id passwords, JWT access tokens in HTTP-only cookies, refresh token rotation, CSRF protection, and role-based access control. All account operations must be audited.

**Key security decisions:**
- Argon2id: `time_cost=2`, `memory_cost=65536`, `parallelism=2`
- 30-min access tokens + 7-day refresh tokens; refresh tokens stored **hashed** in DB
- HTTP-only cookies: `SameSite=None;Secure` in production, `SameSite=Lax` in development
- CSRF check on all mutating methods
- Last-admin guard uses a row lock to prevent race conditions
- Password capped at 128 chars (prevents Argon2 DoS)

### Exact prompt

```
Backend Step 2: Authentication. Frontend only, mock data, typed service layer, existing design system.

Read the codebase first. Check backend/app/, backend/migrations/, docker-compose.yml,
backend/requirements.txt and docs/ before writing any code. Do not rebuild anything
that already exists. Do not touch the frontend, backend/data/, or the shop_analytics
migration. Do not implement the LangGraph agent, SQL validation or query execution.

════════════════════════════════════════════════════════
1. NEW DEPENDENCIES  (add to backend/requirements.txt)
════════════════════════════════════════════════════════

argon2-cffi>=23.1,<25.0      # Argon2id password hashing
PyJWT>=2.8,<3.0              # JWT creation and validation
slowapi>=0.1.9               # rate limiting (wraps `limits`)

════════════════════════════════════════════════════════
2. CONFIGURATION  (extend backend/app/core/config.py)
════════════════════════════════════════════════════════

Add to the existing Settings class — do not replace any existing fields:

  secret_key: SecretStr         # already exists as a placeholder; it signs JWTs
  jwt_algorithm: str = "HS256"
  access_token_expire_minutes: int = 30
  refresh_token_expire_days: int = 7

  seed_admin_name: str = ""
  seed_admin_email: str = ""
  seed_admin_password: SecretStr = Field(default=SecretStr(""))

  # Deployment: exact frontend origin for CORS and cookie SameSite=None.
  # Already exists as frontend_url: str = "http://localhost:5173"
  # No change needed to this field.

════════════════════════════════════════════════════════
3. APP DATABASE MODELS  (new file: backend/app/models/app.py)
════════════════════════════════════════════════════════

Add AppBase = DeclarativeBase() to backend/app/database/base.py alongside the
existing AnalyticsBase. AppBase targets the querypilot database.

Add get_app_engine() to backend/app/database/connection.py:
  - connects as the owner role to the querypilot database
  - use settings.database_url (already exists in config)
  - pool_pre_ping=True, connect_args timezone=UTC

Create backend/app/models/app.py with three models on AppBase:

User
  id              integer  PK identity
  name            text     NOT NULL
  email           text     NOT NULL UNIQUE
  password_hash   text     NOT NULL
  role            text     nullable  CHECK role IN ('analyst','reviewer','admin')
  status          text     NOT NULL  CHECK status IN ('pending','active','rejected','deactivated')
                                     DEFAULT 'pending'
  reason          text     NOT NULL  (access request reason)
  decided_by_id   integer  FK → users.id  nullable
  decided_at      timestamptz nullable
  rejection_reason text    nullable
  deactivated_at  timestamptz nullable
  created_at      timestamptz NOT NULL DEFAULT now()
  updated_at      timestamptz NOT NULL DEFAULT now()

  Index on email, status, created_at.

RefreshToken
  id          integer   PK identity
  user_id     integer   NOT NULL FK → users.id ON DELETE CASCADE
  token_hash  text      NOT NULL UNIQUE   (SHA-256 of the raw token)
  expires_at  timestamptz NOT NULL
  created_at  timestamptz NOT NULL DEFAULT now()

  Index on user_id, expires_at.

AuditLog
  id           integer  PK identity
  at           timestamptz NOT NULL DEFAULT now()
  user_id      integer  NOT NULL FK → users.id   (who performed the action)
  user_name    text     NOT NULL
  action       text     NOT NULL
  target_id    integer  nullable  (the user the action was performed on, if any)
  target_name  text     nullable
  detail       text     nullable
  Index on at, user_id, action.

════════════════════════════════════════════════════════
4. ALEMBIC MIGRATION FOR THE APP DATABASE
════════════════════════════════════════════════════════

The existing migrations/ folder and alembic.ini target shop_analytics.
Create a SEPARATE second Alembic environment for the querypilot database:

  backend/app_migrations/           new folder
    env.py                          mirrors migrations/env.py but uses
                                    get_app_engine() and AppBase.metadata
    script.py.mako                  copy from migrations/
    README                          one line: "querypilot application database"
  backend/app_alembic.ini           mirrors alembic.ini but sets
                                    script_location = app_migrations
                                    and sqlalchemy.url is left blank
                                    (env.py sets it at runtime)

  backend/app_migrations/versions/0001_create_app_tables.py
    Creates users, refresh_tokens, audit_logs with all constraints and indexes.
    Does NOT grant any privileges to querypilot_reader.
    Provides a full downgrade().

Run the migration and confirm it applies cleanly:
  cd backend && alembic -c app_alembic.ini upgrade head

════════════════════════════════════════════════════════
5. SECURITY HELPERS  (new folder: backend/app/auth/)
════════════════════════════════════════════════════════

backend/app/auth/__init__.py  (empty)

backend/app/auth/hashing.py
  Uses argon2-cffi's PasswordHasher with time_cost=2, memory_cost=65536,
  parallelism=2, hash_len=32, salt_len=16 (Argon2id by default).
  Expose:
    hash_password(plain: str) -> str
    verify_password(plain: str, hashed: str) -> bool
      — returns False (never raises) if the hash is invalid or wrong
      — always takes the same time whether the user exists or not
        (call verify_password even when the user is not found,
         passing a dummy hash, to prevent timing-based user enumeration)

backend/app/auth/tokens.py
  ACCESS TOKEN
    Payload: {"sub": str(user_id), "role": role, "status": status,
              "type": "access", "iat": now, "exp": now + 30 min}
    Signed with settings.secret_key using HS256.

  REFRESH TOKEN
    Raw value: secrets.token_urlsafe(32) — delivered in the cookie.
    Stored value: SHA-256(raw) — stored in refresh_tokens.token_hash.
    Never store or log the raw token.

  Cookie helpers (all cookies: httponly=True, secure=True, samesite="none"):
    set_access_cookie(response, token: str)
      max_age = 30 * 60, path = "/"
    set_refresh_cookie(response, token: str)
      max_age = 7 * 24 * 3600, path = "/auth/refresh"
      (restricts the refresh cookie to the refresh endpoint only)
    clear_auth_cookies(response)
      sets both cookies to empty with max_age=0

  Expose:
    create_access_token(user: User) -> str
    decode_access_token(token: str) -> dict   raises jwt.ExpiredSignatureError,
                                               jwt.InvalidTokenError
    create_refresh_token() -> tuple[str, str]  returns (raw, hashed)

backend/app/auth/dependencies.py
  FastAPI dependencies:

  get_current_user(request: Request, db: Session = Depends(get_app_session))
    -> User
    1. Read the access_token cookie.
    2. Decode and validate the JWT.
    3. Load the user from the DB.
    4. Raise HTTP 401 if the cookie is missing, the JWT is invalid/expired, or
       the user is not found.
    5. Raise HTTP 403 if the user's status is not 'active'.

  require_role(*roles: str)
    Returns a dependency that calls get_current_user and raises HTTP 403 if
    the user's role is not in roles.

  Convenience shortcuts:
    require_analyst  = require_role("analyst", "reviewer", "admin")
    require_reviewer = require_role("reviewer", "admin")
    require_admin    = require_role("admin")

════════════════════════════════════════════════════════
6. SERVICES  (new files: backend/app/services/)
════════════════════════════════════════════════════════

backend/app/services/user_service.py
  All DB operations for users and refresh tokens.
  Functions (all take a db: Session parameter):

  get_user_by_id(db, user_id: int) -> User | None
  get_user_by_email(db, email: str) -> User | None
  create_pending_user(db, name, email, password_hash, reason) -> User
  list_users(db, status: str | None, role: str | None, search: str | None) -> list[User]

  approve_user(db, target: User, role: str, decided_by: User) -> User
  reject_user(db, target: User, reason: str, decided_by: User) -> User
  change_role(db, target: User, new_role: str, changed_by: User) -> User
  deactivate_user(db, target: User, by: User) -> User
  reactivate_user(db, target: User, by: User) -> User
    Guard in deactivate_user: raise HTTP 400 if target is the last active admin.

  create_refresh_token(db, user_id: int, token_hash: str, expires_at: datetime) -> RefreshToken
  get_refresh_token(db, token_hash: str) -> RefreshToken | None
  delete_refresh_token(db, token: RefreshToken) -> None
  delete_expired_refresh_tokens(db, user_id: int) -> None

backend/app/services/audit_service.py
  write(db, actor: User, action: str,
        target_id: int | None = None,
        target_name: str | None = None,
        detail: str | None = None) -> AuditLog

  Action name constants (use these everywhere):
    ACCOUNT_SIGNUP       = "account.signup"
    ACCOUNT_APPROVED     = "account.approved"
    ACCOUNT_REJECTED     = "account.rejected"
    ACCOUNT_ROLE_CHANGED = "account.role_changed"
    ACCOUNT_DEACTIVATED  = "account.deactivated"
    ACCOUNT_REACTIVATED  = "account.reactivated"
    ACCOUNT_PASSWORD_CHANGED = "account.password_changed"

════════════════════════════════════════════════════════
7. API ROUTES  (new files: backend/app/api/routes/)
════════════════════════════════════════════════════════

Register all routers in backend/app/main.py with the existing create_app() factory.

── backend/app/api/routes/auth.py  (prefix /auth) ──────────────────────────

Rate limit login and signup to 10 requests/minute per IP using slowapi.
Attach the slowapi Limiter to the FastAPI app in create_app().

POST /auth/signup
  Body: { name, email, password, reason }
  Validation:
    - name: 2–100 chars
    - email: valid format, lowercase, strip whitespace
    - password: 10+ chars, at least one digit, at least one letter
    - reason: 10–500 chars
  If the email already exists, return HTTP 409 with the message
  "An account with this email already exists."
  Hash the password with Argon2id.
  Create the user with status='pending'.
  Write audit log: action=ACCOUNT_SIGNUP, actor=new user.
  Return HTTP 201: { id, name, email, status }

POST /auth/login
  Body: { email, password }
  1. Load the user by email.
  2. Always call verify_password, even if the user is not found (use a dummy
     hash), to prevent timing attacks.
  3. If the user is not found or the password is wrong, return HTTP 401:
     "Incorrect email or password."  (same message for both cases)
  4. If the password is correct but status is 'pending', return HTTP 403:
     "Your account is awaiting admin approval."
  5. If status is 'rejected', return HTTP 403:
     "Your access request was not approved."
     Include rejection_reason in the response body if set.
  6. If status is 'deactivated', return HTTP 403:
     "Your account has been deactivated."
  7. Issue access token and refresh token.
  8. Delete any expired refresh tokens for this user.
  9. Store the new refresh token hash in refresh_tokens.
  10. Set both cookies (SameSite=None; Secure; HttpOnly).
  11. Return HTTP 200: { id, name, email, role, status }

POST /auth/refresh   (path must match the refresh cookie's path=/auth/refresh)
  Read the refresh_token cookie.
  If missing, return HTTP 401.
  Hash it (SHA-256) and look it up in DB.
  If not found or expired, return HTTP 401.
  Load the user. If status != 'active', return HTTP 403.
  DELETE the old refresh token (rotation — a reused token is a replay attack).
  Issue a new access token and a new refresh token.
  Store the new refresh token hash.
  Set both cookies.
  Return HTTP 200: { id, name, email, role, status }

POST /auth/logout
  Requires: valid access token cookie.
  Delete ALL refresh tokens for the current user from the DB.
  Call clear_auth_cookies(response).
  Return HTTP 204.

GET /auth/me
  Requires: get_current_user.
  Return HTTP 200: { id, name, email, role, status }

POST /auth/change-password
  Requires: get_current_user (must be active).
  Body: { current_password, new_password }
  Validate new_password same rules as signup.
  If current_password is wrong, return HTTP 400: "Current password is incorrect."
  Hash the new password with Argon2id.
  Update password_hash on the user.
  Delete all refresh tokens for the user (force re-login on other devices).
  Write audit log: action=ACCOUNT_PASSWORD_CHANGED, actor=user.
  Return HTTP 200: { message: "Password changed." }

── backend/app/api/routes/admin.py  (prefix /admin) ────────────────────────

All endpoints require: require_admin dependency.

GET /admin/users
  Query params: status (optional), role (optional), search (optional, matches
  name or email case-insensitively).
  Return HTTP 200: list of UserAdminView (id, name, email, role, status,
  requestedAt, reason, decidedBy, decidedAt, rejectionReason, deactivatedAt).
  Order: pending first, then by created_at desc.

POST /admin/users/{user_id}/approve
  Body: { role: "analyst" | "reviewer" }
  Target must have status='pending'. If not, return HTTP 409.
  Set status='active', role=body.role, decided_by_id=actor.id, decided_at=now().
  Write audit log: action=ACCOUNT_APPROVED, detail="Approved as {role}".
  Return HTTP 200: UserAdminView.

POST /admin/users/{user_id}/reject
  Body: { reason: str (10-500 chars) }
  Target must have status='pending'. If not, return HTTP 409.
  Set status='rejected', rejection_reason=body.reason,
    decided_by_id=actor.id, decided_at=now().
  Write audit log: action=ACCOUNT_REJECTED, detail=reason.
  Return HTTP 200: UserAdminView.

PATCH /admin/users/{user_id}/role
  Body: { role: "analyst" | "reviewer" }
  If user_id == actor.id, return HTTP 403: "You cannot change your own role."
  Target must have status='active'.
  Write audit log: action=ACCOUNT_ROLE_CHANGED, detail="{old_role} → {new_role}".
  Return HTTP 200: UserAdminView.

POST /admin/users/{user_id}/deactivate
  If user_id == actor.id, return HTTP 403.
  If target is the last active admin, return HTTP 403:
    "Cannot deactivate the last active admin."
  Set status='deactivated', deactivated_at=now().
  Delete all refresh tokens for the target user (force immediate sign-out).
  Write audit log: action=ACCOUNT_DEACTIVATED.
  Return HTTP 200: UserAdminView.

POST /admin/users/{user_id}/reactivate
  Target must have status='deactivated'.
  Set status='active', deactivated_at=None.
  Write audit log: action=ACCOUNT_REACTIVATED.
  Return HTTP 200: UserAdminView.

════════════════════════════════════════════════════════
8. PYDANTIC SCHEMAS  (backend/app/schemas/)
════════════════════════════════════════════════════════

backend/app/schemas/auth.py
  SignUpRequest, LoginRequest, ChangePasswordRequest,
  AuthResponse (id, name, email, role, status),
  TokenRefreshResponse (same as AuthResponse)

backend/app/schemas/admin.py
  UserAdminView (all fields needed by the Users page),
  ApproveRequest, RejectRequest, ChangeRoleRequest

All schemas use Pydantic v2. Passwords are never included in any response schema.

════════════════════════════════════════════════════════
9. SEED SCRIPT  (backend/app/auth/seed.py)
════════════════════════════════════════════════════════

  python -m app.auth.seed          (from backend/, venv active)

Reads SEED_ADMIN_NAME, SEED_ADMIN_EMAIL, SEED_ADMIN_PASSWORD from settings.
If any of the three is empty, print an error and exit 1.
If a user with that email already exists, print "Admin already exists." and exit 0.
Otherwise create an active admin with status='active' and role='admin'.
Write to stdout: "Admin created: {email}".
Never print the password or hash.

════════════════════════════════════════════════════════
10. CORS AND RATE LIMITING  (backend/app/main.py)
════════════════════════════════════════════════════════

Update CORS in create_app():
  allow_origins=[settings.frontend_url]
  allow_credentials=True                  (ADD THIS — required for cookies)
  allow_methods=["*"]
  allow_headers=["*"]

Attach slowapi:
  limiter = Limiter(key_func=get_remote_address)
  app.state.limiter = limiter
  app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

Apply @limiter.limit("10/minute") to POST /auth/login.
Apply @limiter.limit("5/minute") to POST /auth/signup.

════════════════════════════════════════════════════════
11. SESSION FOR THE APP DATABASE
════════════════════════════════════════════════════════

Add to backend/app/database/connection.py:

  AppSessionLocal = sessionmaker(bind=get_app_engine(), ...)

  def get_app_session() -> Iterator[Session]:
      with AppSessionLocal() as session:
          yield session

════════════════════════════════════════════════════════
12. TESTS  (backend/tests/auth/)
════════════════════════════════════════════════════════

All tests use real PostgreSQL (querypilot DB).
Use httpx.AsyncClient / TestClient against the FastAPI app.
Create test users directly via the service layer, not via the API, except where
the test is specifically about the API behaviour.

test_hashing.py — verify_password True/False, corrupt hash, different salts
test_tokens.py — decode payload, ExpiredSignatureError, InvalidTokenError, raw != hashed
test_auth_routes.py — Signup 201/409/422; Login 200/401/403 for all statuses;
  Refresh 200/401 rotation; Logout 204; Me 200/401; Change-password 200/400
test_admin_routes.py — 403 for non-admin; GET list; Approve/Reject/Role/Deactivate/Reactivate;
  last-admin guard; own-role guard
test_seed.py — creates admin; idempotent; exits 1 on missing vars

════════════════════════════════════════════════════════
13. LOCAL DEVELOPMENT NOTE (cookie fix for HTTP)
════════════════════════════════════════════════════════

SameSite=None requires Secure=True which requires HTTPS. Local dev runs on HTTP.
In the cookie helpers in tokens.py, detect the environment:

  secure = settings.app_env != "development"
  samesite = "none" if secure else "lax"

════════════════════════════════════════════════════════
DONE WHEN
════════════════════════════════════════════════════════

- cd backend && alembic -c app_alembic.ini upgrade head  runs cleanly
- python -m app.auth.seed  creates the first admin
- pytest tests/auth/  passes (all tests run against real PostgreSQL)
- pytest tests/db/  still passes (existing tests unchanged)
- uvicorn app.main:app --reload  starts without errors

Report: row counts in users/refresh_tokens/audit_logs after the seed,
all test results, and any open issues. Then stop.
```

### Fixes applied after the agent ran

- **`id` returned as integer:** Backend returns `user.id` as `int`; frontend types use `string`. Noted as known issue, fixed in Step 6.
- **Rate limiting breaks behind proxy:** slowapi is per-process/per-IP; noted for production (needs Redis).

---

## Step 3 — SQL Validation

### Plan

Build a deterministic, fail-closed SQL validation pipeline using SQLGlot. The validator is a pure Python function — no DB, no network calls. It is the only gate between a candidate SQL string and the database.

**Validation pipeline (13 steps):** Parse → Single statement → SELECT only → No SELECT INTO → No writable CTEs → No SET/RESET/SHOW/COPY → No dangerous functions → No locking reads → Table allow-list → No system-schema columns → Sensitive column detection → Cost heuristics → Row limit injection.

Steps 1–10 are blocking (fail immediately). Steps 11–13 set flags and may rewrite SQL but never reject.

### Exact prompt

```
Backend Step 3: SQL Validation. Do not touch the frontend, backend/data/,
or any existing migration. Do not implement the LangGraph agent or query
execution beyond what is specified here. Read the entire backend/ directory
before writing any code.

SQLGlot is already in requirements.txt. No new dependencies are needed.

════════════════════════════════════════════════════════
1. OVERVIEW
════════════════════════════════════════════════════════

The validator is a pure Python function:

    validate(sql: str) -> ValidationResult

It has no database connection, no network calls, no side effects. It takes
a raw SQL string and returns a structured decision. This is the only gate
between a candidate SQL string and the database. The executor (Step 5) must
refuse to run any SQL that has not passed through this function and returned
valid=True.

════════════════════════════════════════════════════════
2. FILE STRUCTURE
════════════════════════════════════════════════════════

backend/app/security/
├── __init__.py          (expose validate and ValidationResult at package level)
├── policy.py            (allow-lists, sensitive columns, limits)
├── cost.py              (cost heuristic helpers)
└── validator.py         (main validate() function and ValidationResult)

backend/app/schemas/query.py
  ValidateRequest, ValidateResponse, CostEstimateSchema

backend/app/api/routes/query.py
  POST /query/validate

backend/tests/security/
├── __init__.py
├── conftest.py
├── test_validator.py    (pure unit tests, no DB)
└── test_execute.py      (integration: validated SQL runs against real PostgreSQL)

════════════════════════════════════════════════════════
3. POLICY  (backend/app/security/policy.py)
════════════════════════════════════════════════════════

ALLOWED_TABLES: frozenset[str] = frozenset({
    "customers", "categories", "suppliers", "products", "promotions",
    "orders", "order_items", "payments", "shipments",
    "inventory", "returns", "reviews",
})

SENSITIVE_COLUMNS: frozenset[tuple[str, str]] = frozenset({
    ("customers", "full_name"),
    ("customers", "email"),
    ("customers", "phone"),
    ("suppliers", "contact_email"),
    ("products", "cost_price"),
})

SENSITIVE_BY_TABLE: dict[str, frozenset[str]] = {
    table: frozenset(col for t, col in SENSITIVE_COLUMNS if t == table)
    for table in {t for t, _ in SENSITIVE_COLUMNS}
}

MAX_ROWS: int = 1000

TABLE_ROW_ESTIMATES: dict[str, int] = {
    "customers": 2_000, "categories": 10, "suppliers": 40,
    "products": 300, "promotions": 15, "orders": 20_000,
    "order_items": 50_000, "payments": 21_000, "shipments": 19_000,
    "inventory": 300, "returns": 3_700, "reviews": 5_000,
}

DANGEROUS_FUNCTIONS: frozenset[str] = frozenset({
    "pg_sleep", "pg_read_file", "pg_write_file", "pg_ls_dir",
    "pg_cancel_backend", "pg_terminate_backend",
    "pg_execute_server_program",
    "lo_import", "lo_export", "lo_create", "lo_unlink",
    "inet_client_addr", "inet_server_addr",
})

FORBIDDEN_SCHEMAS: frozenset[str] = frozenset({
    "pg_catalog", "information_schema", "pg_toast",
    "pg_temp", "pg_toast_temp",
})

APPROVAL_ROW_SCAN_THRESHOLD: int = 500_000
MAX_JOINS_BEFORE_APPROVAL: int = 4

════════════════════════════════════════════════════════
4. RESULT TYPE
════════════════════════════════════════════════════════

@dataclass
class CostEstimate:
    rows_scanned: int
    plan_cost: float
    estimated_seconds: float

@dataclass
class ValidationResult:
    valid: bool
    sql: str | None             # rewritten SQL (LIMIT injected) if valid; None if invalid
    errors: list[str]
    warnings: list[str]
    sensitive_columns: list[str]
    needs_approval: bool
    cost_estimate: CostEstimate | None

════════════════════════════════════════════════════════
5. VALIDATION PIPELINE
════════════════════════════════════════════════════════

def validate(sql: str) -> ValidationResult:

Steps 1–10 are blocking (fail immediately on first failure).
Steps 11–13 are non-blocking (set flags, may rewrite SQL).

STEP 1 — Parse with sqlglot.parse(sql.strip(), dialect="postgres").
  Reject on ParseError or empty result: "SQL could not be parsed."

STEP 2 — Single statement.
  Reject if len(parsed) != 1: "Only a single SQL statement is allowed."

STEP 3 — SELECT only.
  Reject if not isinstance(statement, sqlglot.exp.Select):
  "Only SELECT statements are allowed. Got: {type name}."

STEP 4 — No SELECT INTO.
  Reject if statement.args.get("into") is not None:
  "SELECT INTO is not allowed."

STEP 5 — No writable CTEs.
  For each CTE, walk its subtree.
  Reject if any node is Insert, Update, Delete, Create, Drop, AlterTable:
  "Data-modifying CTEs are not allowed."

STEP 6 — No SET / RESET / SHOW / COPY.
  Reject on Command, Transaction, Commit, Rollback, SavePoint.
  Also reject by string prefix: SET, RESET, SHOW, COPY, CALL, EXECUTE.
  Reject EXPLAIN: "Use the /query/validate endpoint. EXPLAIN is not allowed."

STEP 7 — No dangerous functions.
  Walk find_all(exp.Anonymous) and all exp.Func subclasses.
  Reject if name (lowercase) in DANGEROUS_FUNCTIONS:
  "Function '{name}' is not allowed."

STEP 8 — No locking reads.
  Reject if statement.find(sqlglot.exp.Lock) is not None:
  "FOR UPDATE and FOR SHARE are not allowed."

STEP 9 — Table allow-list.
  For each exp.Table node:
    schema = (table.args.get("db") or ...).lower()
    name   = table.name.lower()
    Reject if schema in FORBIDDEN_SCHEMAS or name not in ALLOWED_TABLES.

STEP 10 — No system-schema column references.
  Reject if any column has a table qualifier in FORBIDDEN_SCHEMAS.

STEP 11 — Sensitive column detection (non-blocking).
  Build alias map: alias → real table name.
  Collect referenced_columns: (table, column) tuples.
  On SELECT *: add all sensitive columns of all referenced tables.
  If sensitive_columns non-empty: set needs_approval=True.

STEP 12 — Cost heuristics (non-blocking).
  Call estimate_cost(statement, referenced_tables).
  If rows_scanned >= APPROVAL_ROW_SCAN_THRESHOLD: needs_approval=True.

STEP 13 — Row limit injection (non-blocking, rewrites SQL).
  If no LIMIT: inject LIMIT 1000, add warning.
  If LIMIT > MAX_ROWS: reduce to MAX_ROWS, add warning.
  If LIMIT is not a plain integer literal: reject.
  Serialise result: result.sql = statement.sql(dialect="postgres").

════════════════════════════════════════════════════════
6. COST HEURISTICS  (backend/app/security/cost.py)
════════════════════════════════════════════════════════

def estimate_cost(statement, referenced_tables) -> CostEstimate:

  base = sum(TABLE_ROW_ESTIMATES.get(t, 1_000) for t in referenced_tables)
  join_count = number of exp.Join nodes
  cross_join = any CROSS JOIN

  If cross_join: rows_scanned = base ** 2
  Elif full_scan_tables: rows_scanned = base * max(join_count, 1)
  Else: rows_scanned = base

  plan_cost = rows_scanned / 1_000
  estimated_seconds = rows_scanned / 100_000

  If join_count > MAX_JOINS_BEFORE_APPROVAL:
    set needs_approval=True in the ValidationResult (caller checks this).

════════════════════════════════════════════════════════
7. PYDANTIC SCHEMAS  (backend/app/schemas/query.py)
════════════════════════════════════════════════════════

class ValidateRequest(BaseModel):
    sql: str = Field(..., min_length=1, max_length=8_000)

class CostEstimateSchema(BaseModel):
    rows_scanned: int
    plan_cost: float
    estimated_seconds: float

class ValidateResponse(BaseModel):
    valid: bool
    sql: str | None
    errors: list[str]
    warnings: list[str]
    sensitive_columns: list[str]
    needs_approval: bool
    cost_estimate: CostEstimateSchema | None

════════════════════════════════════════════════════════
8. API ROUTE  (backend/app/api/routes/query.py)
════════════════════════════════════════════════════════

POST /query/validate
  Auth: get_current_user (any active role).
  Body: ValidateRequest
  Call validate(request.sql).
  Return HTTP 200: ValidateResponse (always 200; valid=False is not an error).
  Never return HTTP 422 for an invalid SQL string.

════════════════════════════════════════════════════════
9. UNIT TESTS  (backend/tests/security/test_validator.py)
════════════════════════════════════════════════════════

Valid queries (must return valid=True):
  Simple SELECT with WHERE; JOIN; GROUP BY/HAVING/ORDER BY; read-only CTE;
  subquery in WHERE; window function; aggregate; no LIMIT (auto-added);
  LIMIT 500; LIMIT 2000 (reduced); all 15 questions from test_questions.md.

Invalid queries (must return valid=False):
  INSERT/UPDATE/DELETE/DROP/CREATE; writable CTE; SELECT INTO; SET/RESET/COPY;
  EXPLAIN; pg_sleep; pg_read_file; lo_import; two statements; unknown table
  (users — the app table); pg_catalog table; information_schema; FOR UPDATE;
  unparseable SQL; LIMIT as subquery.

Sensitive column detection (must return needs_approval=True):
  SELECT email FROM customers; aliased; qualified; wildcard on sensitive table;
  cost_price; contact_email; JOIN touching sensitive column.

No approval needed (must return needs_approval=False):
  Non-sensitive columns only; SELECT * FROM categories (no sensitive columns).

Cost heuristics:
  Full table scan on orders; 5 JOINs → needs_approval=True; small table.

════════════════════════════════════════════════════════
10. INTEGRATION TESTS  (backend/tests/security/test_execute.py)
════════════════════════════════════════════════════════

Requires real PostgreSQL. For each of the 15 test questions:
  1. Run validate(sql) → assert valid=True.
  2. Execute result.sql against shop_analytics as the reader role.
  3. Assert row count or first result matches expected_answers.json.

Also test belt-and-suspenders: reader role blocks DML even if validator missed it.

════════════════════════════════════════════════════════
DONE WHEN
════════════════════════════════════════════════════════

- pytest tests/security/test_validator.py  passes (no DB)
- pytest tests/security/test_execute.py    passes (needs PostgreSQL)
- pytest tests/auth/ tests/db/             still pass
- POST /query/validate returns correct responses via Swagger
- uvicorn app.main:app --reload starts without errors

Report: total test count, any cases that behaved differently,
and validation results for all 15 questions. Then stop.
```

### Fixes applied after the agent ran

1. **Outermost LIMIT only:** Initial `find()` for LIMIT matched LIMIT inside subqueries. Fixed to check only the outermost LIMIT.
2. **CTE scope resolution:** CTE names were not recognised as "allowed tables". Fixed by resolving CTE names per scope before checking table references.
3. **`COUNT(*)` wildcard exemption:** `COUNT(*)` and `EXISTS(SELECT *)` were initially rejected as wildcard references. Added explicit exemptions.
4. **Dangerous function blocklist extended:** Added `set_config`, `current_setting`, `nextval`, `query_to_xml`, `pg_*`, `lo_*`, `dblink*`.
5. **Whole-row reference detection added:** `SELECT c FROM customers c` and `row_to_json(c)` were not caught by column-level checks.

**Known issue deferred to pre-Step-6:**
- **Alias false positive:** `SELECT COUNT(*) AS customers FROM orders ORDER BY customers DESC` was incorrectly flagged because "customers" in ORDER BY was matched as a whole-row reference to the `customers` table.

---

## Step 4 — LangGraph Agent

### Plan

Build a stateful LangGraph graph in `ai/` (never imports from `backend/` except validator and engine injected as dependencies). The backend imports `ai/` as a library — the boundary is one-way.

**Graph nodes:** build_context → generate_sql → validate_sql → (route) → execute_sql → format_result

**Gemini cascade:** `gemini-3.8-flash` → ... → `gemini-2.5-pro` via `.with_fallbacks()`; `max_retries=0`, `timeout=30s`

**Key safety constraint:** Executor sets `statement_timeout` and `default_transaction_read_only` per connection — not relying on role-level defaults.

### Exact prompt

```
Backend Step 4: LangGraph agent. Do not touch the frontend, backend/data/,
existing migrations, or the SQL validator. Read the entire backend/ and the
existing requirements.txt before writing any code.

All AI code goes in a top-level ai/ folder next to backend/ and frontend/.
The ai/ package uses the same virtual environment as backend/ — no separate
install. The backend imports from ai/; ai/ must never import from backend/.
Pass every dependency (validator, engines, settings) in as arguments.

════════════════════════════════════════════════════════
1. GEMINI SETUP  (ai/llm.py)
════════════════════════════════════════════════════════

from langchain_google_genai import ChatGoogleGenerativeAI

FREE_MODEL_NAMES = [
    "gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.6-flash",
    "gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite",
    "gemini-3-flash-preview", "gemini-2.5-flash", "gemini-2.5-flash-lite",
    "gemini-2.5-pro",
]

def build_llm(api_key: str) -> ChatGoogleGenerativeAI:
    models = [
        ChatGoogleGenerativeAI(model=name, google_api_key=api_key,
                               max_retries=0, timeout=30)
        for name in FREE_MODEL_NAMES
    ]
    primary = models[0]
    return primary.with_fallbacks(
        models[1:],
        exceptions_to_allow=(Exception,),
    )

════════════════════════════════════════════════════════
2. FILE STRUCTURE
════════════════════════════════════════════════════════

ai/
├── __init__.py
├── llm.py
├── agent/
│   ├── __init__.py
│   ├── state.py
│   ├── prompts.py
│   ├── nodes.py
│   └── graph.py
└── schema/
    ├── __init__.py
    └── context.py

backend/app/services/query_service.py    (thin caller, returns AgentState)
backend/tests/agent/
├── __init__.py
├── conftest.py
├── test_nodes.py
├── test_graph.py
└── test_integration.py

════════════════════════════════════════════════════════
3. AGENT STATE  (ai/agent/state.py)
════════════════════════════════════════════════════════

class SqlAttempt(TypedDict):
    sql: str
    rewritten_sql: str | None
    validation_errors: list[str]
    execution_error: str | None

class AgentState(TypedDict):
    question: str
    run_id: str
    user_id: int
    max_retries: int
    schema_context: str | None
    attempts: list[SqlAttempt]
    retry_count: int
    validation_result: dict | None
    rows: list[dict[str, Any]] | None
    columns: list[dict[str, Any]] | None
    execution_ms: int | None
    finding: str | None
    chart_spec: dict | None
    no_chart_reason: str | None
    status: str
    trail: list[TrailStepDict]
    error: dict | None

════════════════════════════════════════════════════════
4. SCHEMA CONTEXT  (ai/schema/context.py)
════════════════════════════════════════════════════════

def build_schema_context(today: date | None = None) -> str:

Build from: policy.py constants + AnalyticsBase.metadata introspection.

Output format:
  DATABASE: shop_analytics (PostgreSQL 16)

  TABLES
  ------
  customers (≈2,000 rows)
    id          integer   PK
    full_name   text      ⚠ SENSITIVE
    ...

  RELATIONSHIPS
  -------------
  orders.customer_id → customers.id
  ...

  BUSINESS DEFINITIONS
  --------------------
  Net revenue: (quantity × unit_price) − discount − refunds, for
  orders with status IN ('delivered','completed'), using order_date.
  Last quarter: {quarter label} ({start_date} to {end_date})
  Current date: {today}

  NOTES
  -----
  - ⚠ SENSITIVE columns require human approval before the query runs.
  - Only the tables listed above are accessible. No system tables.
  - Do not add a LIMIT clause; it is added automatically (max 1 000 rows).

════════════════════════════════════════════════════════
5. PROMPTS  (ai/agent/prompts.py)
════════════════════════════════════════════════════════

SYSTEM_PROMPT_TEMPLATE:
  You are a PostgreSQL SQL expert for a retail company's analytics database.
  Your ONLY job is to write a single SELECT statement that answers the user's question.

  HARD RULES:
  - Write exactly one SELECT statement.
  - No INSERT, UPDATE, DELETE, DROP, CREATE, ALTER, TRUNCATE, COPY.
  - No SET, RESET, SHOW, EXECUTE, EXPLAIN.
  - No writable CTEs. No SELECT INTO. No FOR UPDATE or FOR SHARE.
  - Only use the tables and columns listed in the schema below.
  - No pg_catalog, information_schema, or any system schema.
  - No functions: pg_sleep, pg_read_file, lo_import, or similar.
  - Do not add a LIMIT clause.

  Respond with ONLY the SQL query inside a ```sql code block.
  No explanation, no commentary, no alternatives.

  {schema_context}

def build_first_attempt_message(question: str) -> str:
  Return: f"Question: {question}"

def build_retry_message(question, attempt, attempt_number) -> str:
  Returns the question + "Attempt N failed." + SQL + error.

════════════════════════════════════════════════════════
6. NODES  (ai/agent/nodes.py)
════════════════════════════════════════════════════════

All nodes: (state: AgentState) -> dict  (return only changed keys)

── generate_sql_node ────────────────────────────────────────────────────────
Build message; call LLM; extract SQL from ```sql block or plain SELECT.
If no SQL found, return failed attempt.
Append to attempts, increment retry_count.

── validate_sql_node ────────────────────────────────────────────────────────
sql = attempts[-1]["sql"]
result = validate(sql)
Store rewritten_sql back into last attempt.

── execute_sql_node ─────────────────────────────────────────────────────────
ALWAYS set before executing — do not rely on role defaults:
  SET default_transaction_read_only = on
  SET statement_timeout = '10s'

Execute using get_analytics_reader_engine().
Map columns: "integer" for Integer, "currency" for Numeric, "text" for all else.
On timeout: return status="timed_out".
On other SQLAlchemyError: store in attempt's execution_error.

── format_result_node ───────────────────────────────────────────────────────
If no rows: return status="no_rows".

FINDING — call Gemini once more with up to 5 rows. One sentence, specific numbers.

CHART TYPE — programmatic, no LLM:
  numeric_cols = [c for c in columns if c["kind"] in ("currency","integer","percent")]
  text_cols = [c for c in columns if c["kind"] == "text"]

  Rule 1 (number): n_rows==1 and len(numeric_cols)==1
  Rule 2 (line): n_rows>=2, text_cols[0] key matches date pattern, numeric_cols
    → kind="line", x=text_cols[0], y=numeric_cols[-1]
  Rule 3 (bar): n_rows>=2, text_cols, numeric_cols, n_rows<=30
    → kind="bar", category=text_cols[0], value=numeric_cols[-1]
  Rule 4: no chart, no_chart_reason="Results are best shown as a table."

════════════════════════════════════════════════════════
7. ROUTING  (ai/agent/graph.py)
════════════════════════════════════════════════════════

after_validate(state) -> str:
  if valid and needs_approval: return "awaiting_approval"
  if valid: return "execute"
  if retry_count <= max_retries: return "retry"
  if "not in the allow-list" or "not allowed" in errors: return "blocked"
  return "failed"

after_execute(state) -> str:
  if status == "timed_out": return "end"
  if no execution_error: return "format"
  if retry_count <= max_retries: return "retry"
  return "failed"

════════════════════════════════════════════════════════
8. GRAPH  (ai/agent/graph.py)
════════════════════════════════════════════════════════

START → build_context → generate → validate → (after_validate) →
  awaiting_approval → END
  execute → (after_execute) → format → END
  retry → generate  (loop)
  blocked/failed → END

Set status="retried" in format_result_node when retry_count > 0 and status would be "success".

════════════════════════════════════════════════════════
9. QUERY SERVICE  (backend/app/services/query_service.py)
════════════════════════════════════════════════════════

This is the ONLY file in backend/ that imports from ai/.

def run_query(question, run_id, user_id) -> AgentState:
    agent = get_agent()
    initial_state = { ... all fields ... }
    return agent.invoke(initial_state)

════════════════════════════════════════════════════════
10. TESTS
════════════════════════════════════════════════════════

test_nodes.py — each node in isolation with mocked LLM/validator/engine:
  build_schema_context: 12 tables, SENSITIVE markers, Last quarter date, idempotent
  generate_sql: extracts from ```sql, plain SELECT, no SQL → failed attempt, retry message
  validate_sql: calls validator, stores rewritten_sql, updates trail
  execute_sql: sets statement_timeout + read_only, maps kinds, timeout, execution_error
  format_result: no_rows, LLM finding, number/bar/line/fallback chart rules, retried status

test_graph.py — full graph with mocked LLM+validator:
  Happy path, retry, exhausted retries, needs_approval, policy block, timeout, no_rows

test_integration.py — skipped without GOOGLE_API_KEY, real PostgreSQL:
  5 questions including one simple aggregation, one JOIN, one that triggers awaiting_approval.
  Assert status in ("success","retried","awaiting_approval") appropriately.

════════════════════════════════════════════════════════
DONE WHEN
════════════════════════════════════════════════════════

- pytest tests/agent/test_nodes.py + test_graph.py pass (no DB, no API key)
- pytest tests/agent/ tests/security/ tests/auth/ tests/db/ all pass
- If GOOGLE_API_KEY set: integration tests pass
- run_query() callable from Python shell

Report: test counts, integration question statuses, any spec deviations. Then stop.
```

### Fixes applied after the agent ran

1. **`SET TRANSACTION READ ONLY` per connection:** Initial relied on role defaults. Fixed to explicitly set read-only per transaction.
2. **`exceptions_to_handle` LangChain API:** Wrong keyword argument for the cascade fallback. Fixed to `exceptions_to_handle`.
3. **"Retried" status:** Spec said `status='delivered'`. Changed to `status='retried'` (>1 attempt).
4. **Percent column scaling:** Results with percent values not scaled. Fixed in executor output mapping.
5. **>30 categories → table:** Chart rule added to suppress charts when >30 categories.

---

## Step 5 — Query Persistence, Approvals, History, Audit API

### Plan

Wire the agent into the web API with full persistence. Every question creates a `query_runs` row; each SQL attempt creates a `query_attempts` row; sensitive/expensive queries create a `query_approvals` row that a reviewer must decide before the run can resume.

**Key rules:** Admins cannot ask queries. Reviewers cannot decide their own queries (403). Re-validation of stored SQL required before resuming after approval. Sensitive query result rows never persisted to DB.

### Exact prompt

```
Backend Step 5: Persistence, approvals, history and audit API.
Do not touch the frontend, backend/data/, the SQL validator, or the
shop_analytics migration. Read the full backend/ and ai/ before writing
any code. Build on what already exists — do not rewrite auth, the validator,
or the agent.

════════════════════════════════════════════════════════
1. AGENT STATE CHANGE  (ai/agent/state.py + ai/agent/graph.py)
════════════════════════════════════════════════════════

Add two boolean fields to AgentState (default False):
    approval_granted: bool
    skip_to_execution: bool

Modify generate_sql_node:
    If state.get("skip_to_execution"): return {}

Modify validate_sql_node:
    If state.get("skip_to_execution"): return {}

Modify after_validate:
    if state.get("skip_to_execution") and state.get("approval_granted"):
        return "execute"
    # Existing logic unchanged

════════════════════════════════════════════════════════
2. DATABASE MIGRATION  (0002_create_query_tables.py)
════════════════════════════════════════════════════════

── query_runs ───────────────────────────────────────────────────────────────
id, run_id (text UNIQUE), user_id FK, question, status CHECK(...),
finding, chart_spec jsonb, no_chart_reason, columns jsonb, rows jsonb,
execution_ms, error jsonb, trail jsonb NOT NULL DEFAULT '[]',
sensitive_columns jsonb, cost_estimate jsonb,
saved_state jsonb (full AgentState; only while awaiting_approval; cleared on completion),
created_at, completed_at

── query_attempts ───────────────────────────────────────────────────────────
id, query_run_id FK CASCADE, attempt_number, sql, rewritten_sql,
validation_errors jsonb, execution_error, created_at

── query_approvals ──────────────────────────────────────────────────────────
id, query_run_id FK UNIQUE, reason, estimate jsonb,
status CHECK('pending','approved','rejected') DEFAULT 'pending',
requested_by_id FK, decided_by_id FK nullable, decided_at nullable,
rejection_reason nullable, created_at

── ALTER audit_logs ─────────────────────────────────────────────────────────
ADD COLUMN meta jsonb nullable
(holds action-specific data; never stores result rows)

════════════════════════════════════════════════════════
3. SERVICES
════════════════════════════════════════════════════════

── query_run_service.py ─────────────────────────────────────────────────────
create_run(db, run_id, user_id, question) -> QueryRun
update_run_from_state(db, run, state) -> QueryRun
  Maps AgentState → QueryRun. Sets completed_at for terminal statuses.
  Clears saved_state on terminal status.
save_attempts(db, run, attempts) -> None
get_run_by_run_id(db, run_id) -> QueryRun | None
list_runs(db, user_id, status, search, limit, offset) -> (list[QueryRun], int)

── approval_service.py ──────────────────────────────────────────────────────
create_approval(db, run, state) -> QueryApproval
  Stores full AgentState as run.saved_state.
get_approval_by_run_id(db, query_run_id) -> QueryApproval | None
list_pending_approvals(db, limit, offset) -> (list, int)

approve(db, approval, reviewer, agent) -> AgentState
  Guard: 403 if approval.requested_by_id == reviewer.id
  Guard: 409 if approval.status != 'pending'
  Set approval.status='approved'.
  Load saved_state. Set approval_granted=True, skip_to_execution=True.
  Invoke agent. Return final_state.

reject(db, approval, reviewer, reason) -> None
  Same guards.
  Set approval.status='rejected'.
  Update run: status='rejected', completed_at=now(), saved_state=None.

── query_service.py ─────────────────────────────────────────────────────────
def run_query(db, question, user_id) -> tuple[QueryRun, AgentState]:
  run_id = str(uuid4())
  run = create_run(db, run_id, user_id, question)
  db.commit()
  state = get_agent().invoke({...initial state...})
  update_run_from_state(db, run, state)
  save_attempts(db, run, state["attempts"])
  if state["status"] == "awaiting_approval":
      create_approval(db, run, state)
  db.commit()
  return run, state

════════════════════════════════════════════════════════
4. AUDIT LOG ENTRIES FOR QUERY EVENTS
════════════════════════════════════════════════════════

Add constants: QUERY_COMPLETED, QUERY_APPROVED, QUERY_REJECTED

After run_query (any terminal status except awaiting_approval):
  write(db, actor=user, action=QUERY_COMPLETED,
        meta={question, status, sql, row_count, duration_ms, run_id})

After approve(): QUERY_APPROVED by reviewer + QUERY_COMPLETED by requester
After reject(): QUERY_REJECTED by reviewer

════════════════════════════════════════════════════════
5. PYDANTIC SCHEMAS
════════════════════════════════════════════════════════

AskRequest: question str (3–2000 chars)
SqlAttemptSchema: sql, rewritten_sql, validation_errors, execution_error
ApprovalInfoSchema: reason, estimate, status, decided_by, decided_at, rejection_reason
QueryRunResponse: id (run_id string), question, asked_by_id, asked_by_name,
  created_at, status, finding, attempts, columns, rows, chart, no_chart_reason,
  trail, execution_ms, approval, blocked, error
RunSummaryResponse: id, question, asked_by_name, created_at, status, row_count
HistoryResponse: items, total, limit, offset
ApprovalListItem: run_id, question, requested_by, requested_at, sql, reason, estimate, sensitive_columns
ApprovalsListResponse: items, total
AuditEntryResponse: id, at, user_id, user_name, action, target_id, target_name, detail, meta

════════════════════════════════════════════════════════
6. API ROUTES
════════════════════════════════════════════════════════

POST /query/ask
  Auth: require_role("analyst","reviewer")
  25s timeout guard: asyncio.wait_for(); on timeout return 202 with status='running'.
  Rate limit: 10/min.
  Return 200: QueryRunResponse.

GET /query/history
  Auth: analyst/reviewer. Returns current user's runs only.
  Params: status, search, limit, offset.

GET /query/{run_id}
  Auth: analyst/reviewer. Owner + any reviewer can view.

GET /approvals
  Auth: reviewer. Returns pending, oldest first.

POST /approvals/{run_id}/approve
  403 if reviewer is the run's owner.
  409 if already decided.
  Returns completed QueryRunResponse.

POST /approvals/{run_id}/reject
  Body: { reason (10–500 chars) }
  Same guards.

GET /audit
  Auth: reviewer/admin.
  reviewer: query.* entries only.
  admin: all entries.
  Params: action prefix, search, limit, offset. Order: at DESC.

════════════════════════════════════════════════════════
7. TESTS
════════════════════════════════════════════════════════

tests/query/test_query_routes.py:
  POST /query/ask: 200 shape, run saved, attempts saved, audit entry, 403 for admin, 422 short
  GET /query/history: own runs only, status/search/pagination
  GET /query/{run_id}: owner 200, reviewer 200, analyst non-owner 403, 404

tests/approvals/test_approvals.py:
  GET /approvals: reviewer 200, analyst/admin 403
  POST approve: 200, audit entries, saved_state cleared, 403 self-approve, 409 already decided, 404
  POST reject: 200, audit entry, 403 self-reject, 409, 422 short reason

tests/audit/test_audit.py:
  reviewer only query.*, admin all, action filter, search, pagination, 403 analyst, at DESC order

tests/agent/test_approval_resumption.py:
  skip_to_execution skips generate and validate; after_validate returns "execute";
  full graph skips to execute with skip_to_execution=True

════════════════════════════════════════════════════════
DONE WHEN
════════════════════════════════════════════════════════

- alembic -c app_alembic.ini upgrade head  applies cleanly
- pytest tests/query/ tests/approvals/ tests/audit/ tests/agent/ all pass
- pytest tests/auth/ tests/security/ tests/db/ no regressions
- POST /query/ask, GET /query/history, GET /approvals and GET /audit
  all respond correctly via Swagger with a real signed-in session
- Reviewer cannot approve their own query (verified live)
- saved_state is null in DB after a run completes

Report: total test count, Swagger checks, any open issues. Then stop.
```

### Fixes applied after the agent ran

1. **Resume loop fix:** When stored SQL failed re-validation on approval, the agent entered a recursion loop. Fixed by detecting the "resume" state flag and failing immediately on bad re-validation.
2. **Generic error messages:** Agent's initial `str(exc)` leaked internal Python exception details. Fixed to return a generic message; original exception logged server-side only.
3. **Startup stale-run cleanup:** Runs stuck in `status='running'` from a crash left permanently running. Added a `_cleanup_stale_runs()` lifespan hook.
4. **Cancel endpoint:** Added `POST /query/{run_id}/cancel` — rejects any pending approval atomically before marking the run as cancelled.
5. **`row_count` column (migration 0003):** History query was computing row count with `jsonb_array_length()` join, breaking for sensitive runs. Added a dedicated `row_count INTEGER` column.
6. **Sensitive rows never persisted:** Initial implementation stored result rows unconditionally. Fixed in `update_run_from_state`: if `validation.sensitive_columns` is non-empty, `run.rows = None`.
7. **Validator alias false positive:** Output alias sharing a name with a sensitive table incorrectly triggered approval. Fixed by collecting output aliases before whole-row reference detection.
8. **`PATCH /auth/me` endpoint:** Added `PATCH /auth/me` with `UpdateMeRequest(name: str)` for the Profile page.
9. **`GET /schema` endpoint:** Created `app/api/routes/schema.py` with schema metadata from SQLAlchemy introspection.
10. **`choose_chart` fix:** Chart selection always used `columns[1]`. Fixed to use last numeric column as value.
11. **Integration test Q1:** Gemini wrote a multi-CTE query with ~9 joins, correctly parking at `awaiting_approval`. Test updated to expect `awaiting_approval`.

---

## Pre-Step-6 Fixes

### Exact prompt

```
Pre-Step-6 fixes. Work on backend/, ai/ and frontend/src/pages/PrivacyPage.tsx
only. Read each file before changing it. Do not touch the shop_analytics
migration, any test that is already passing, or any other frontend file.

════════════════════════════════════════════════════════
FIX 1 — Validator alias false positive
(app/security/validator.py + tests/security/test_known_issues.py)
════════════════════════════════════════════════════════

Problem: an output alias that shares a name with a sensitive table or
sensitive column incorrectly triggers the whole-row reference detection.

    SELECT COUNT(*) AS customers FROM orders ORDER BY customers
    SELECT SUM(amount) AS cost_price FROM payments ORDER BY cost_price

Fix: collect all output aliases from the SELECT list (sqlglot.exp.Alias nodes).
Before flagging a bare name as a whole-row or sensitive-column reference,
check whether that name appears in the output aliases. If it does, skip it.

Must NOT change behaviour for genuine whole-row references:
    SELECT c FROM customers c           → still flagged
    SELECT row_to_json(c) FROM customers c  → still flagged

After the fix the two xfails become normal passing tests. Remove xfail markers.

════════════════════════════════════════════════════════
FIX 2 — Sensitive rows not persisted
(app_migrations/versions/0003_add_row_count.py  +  app/models/app.py
 app/services/query_run_service.py  +  app/schemas/query.py)
════════════════════════════════════════════════════════

a) Migration 0003: ADD COLUMN row_count integer nullable TO query_runs.
   Full downgrade (DROP COLUMN).

b) app/models/app.py: add row_count: Mapped[int | None] to QueryRun.

c) query_run_service.update_run_from_state():
   Always set:
     run.row_count = len(state["rows"]) if state.get("rows") else None
   Then:
     if state.get("sensitive_columns"):
         run.rows = None        # never persist PII
     else:
         run.rows = state.get("rows")

d) app/schemas/query.py: add row_count: int | None to RunSummaryResponse.

e) Tests: sensitive run → rows is None, row_count correct.
   Non-sensitive run → rows still persisted.

════════════════════════════════════════════════════════
FIX 3 — id returned as integer, frontend expects string
(app/schemas/query.py)
════════════════════════════════════════════════════════

In QueryRunResponse and RunSummaryResponse:
  id: str    maps to the run_id column, not the integer pk

════════════════════════════════════════════════════════
FIX 4 — Stale running runs on server restart
(app/main.py)
════════════════════════════════════════════════════════

Add a FastAPI lifespan startup handler. On startup:
  - Query for all query_runs with status='running'.
  - Set each to status='failed', completed_at=now(),
    error={"title": "Server restarted", "message":
           "The server restarted while this query was running."},
    saved_state=None.
  - Commit. Log the count.

════════════════════════════════════════════════════════
FIX 5 — Cancel endpoint
(app/api/routes/query.py + app/services/query_run_service.py
 app/schemas/query.py + tests/query/test_query_routes.py)
════════════════════════════════════════════════════════

POST /query/{run_id}/cancel
Auth: require_role("analyst","reviewer")
  - Load run. 404 if not found.
  - 403 if not the owner.
  - If status 'running': set cancelled, audit, return 200.
  - If status 'awaiting_approval': set cancelled, reject any pending approval
    (decided_by=current_user, rejection_reason="Cancelled by requester"), audit, return 200.
  - Any other status: 409 "Only running or awaiting_approval queries can be cancelled."

Add: QUERY_CANCELLED = "query.cancelled" in audit_service.py.

════════════════════════════════════════════════════════
FIX 6 — Chart picks second column instead of best column
(ai/agent/nodes.py)
════════════════════════════════════════════════════════

For bar and line chart selection, find the value column as the LAST column
whose kind is 'currency', 'integer', or 'percent'. Find the category column
as the FIRST column whose kind is 'text'.

  numeric_cols = [c for c in columns if c['kind'] in ('currency','integer','percent')]
  text_cols    = [c for c in columns if c['kind'] == 'text']

  Rule 1 (number): n_rows==1 and len(numeric_cols)==1
  Rule 2 (line): n_rows>=2, text_cols, numeric_cols, text_cols[0] matches date pattern
    → x=text_cols[0], y=numeric_cols[-1]
  Rule 3 (bar): n_rows>=2, text_cols, numeric_cols, n_rows<=30
    → category=text_cols[0], value=numeric_cols[-1]
  Rule 4: fallback, no chart.

════════════════════════════════════════════════════════
FIX 7 — Privacy page copy
(frontend/src/pages/PrivacyPage.tsx)
════════════════════════════════════════════════════════

Add one paragraph under "How we use your data":

  "When you ask a question, the question text and your database's
  schema are sent to Google Gemini to generate a SQL query. After
  a query runs, up to five rows of non-sensitive results may also
  be sent to Gemini to generate a plain-language summary of the
  answer. Sensitive queries — those that touch personal data such
  as names, email addresses or cost information — are never executed
  without a reviewer's approval, and their results are not retained
  in our database."

Do not change any other text, layout or styling.

════════════════════════════════════════════════════════
DONE WHEN
════════════════════════════════════════════════════════

- pytest tests/security/  — 0 xfails, all pass
- pytest tests/query/ tests/approvals/ tests/agent/  — no regressions
- pytest --tb=short  — full suite green (727+ passed, 0 xfailed)
- alembic -c app_alembic.ini upgrade head applies migration 0003 cleanly
- POST /query/{run_id}/cancel works via Swagger
- uvicorn startup shows stale run cleanup

Report: test count, any cases that behaved differently, then stop.
```

---

## Step 6 — Connect Frontend to Real API

### Plan

Replace the four mock service implementations with real FastAPI clients. The swap point is `frontend/src/services/index.ts`. All component code stays identical. A `VITE_USE_MOCK=true` environment variable restores the mocks instantly.

**Shared infrastructure:** `api.ts` — fetch wrapper with `ApiError` class; dispatches `window.CustomEvent('auth:expired')` on 401; base URL from `VITE_API_URL ?? 'http://localhost:8000'`

| File | Key behaviour |
|---|---|
| `realAuthService.ts` | Maps 401→`invalid_credentials`, 403→pending/rejected/deactivated; swallows 409 signup (no email enumeration) |
| `realQueryService.ts` | POST /query/ask handles 200 (done) and 202 (polls every 2s until terminal); `subscribe` polls /approvals every 10s |
| `realProfileService.ts` | Preferences in `localStorage` keyed by user ID; `changePassword` maps 400→`ProfileError('wrong_current_password')` |
| `realAdminService.ts` | Maps numeric `id` to `string`; maps camelCase backend response to `UserAccount`; maps 403 strings to `AdminError` codes |

`AuthProvider.tsx`: Added `window.addEventListener('auth:expired', ...)` to trigger session refresh on 401.

`frontend/.env.local`: `VITE_API_URL=http://localhost:8000`

### Prompt

This step was implemented directly in this session (no separate coding agent).

### Fixes applied

1. **Missing backend `.env`:** No `backend/.env` existed. Created with all DB credentials and `SECRET_KEY`.
2. **Role passwords:** `querypilot_owner` and `querypilot_reader` passwords were reset via `docker exec` since the provisioning session left no `.env`.
3. **`psycopg` not installed:** Installed with `pip install "psycopg[binary]"`.
4. **`sqlglot` not installed:** Installed via `pip install -r requirements.txt`.
5. **Migration 0003 applied:** `python -m alembic -c app_alembic.ini upgrade head`.
6. **Admin user seeded:** `python -m app.auth.seed` after adding `SEED_ADMIN_*` vars to `backend/.env`.

---

## Running Locally

```bash
# 1. Start PostgreSQL
docker compose up -d

# 2. Start backend (from QueryPilot/backend/)
uvicorn app.main:app --reload --port 8000

# 3. Start frontend (from QueryPilot/frontend/)
npm run dev
```

Open `http://localhost:5173`. Sign in as admin: `mohitnaskar02@gmail.com`.

**To use mock data instead:**
```
# frontend/.env.local
VITE_USE_MOCK=true
```

---

## Security Constraints

| Constraint | Where enforced |
|---|---|
| `.env` files and API keys never committed | `.gitignore` |
| Passwords never logged, printed, or in any response schema | `auth.py`, `schemas/auth.py` |
| LLM-generated SQL never executed directly | `validator.py` runs before any execution |
| Executor sets `statement_timeout` and `default_transaction_read_only` per connection | `ai/agent/nodes.py` execute node |
| `querypilot_reader`: SELECT-only on 12 tables, no access to `querypilot` DB | `provision.py`, PostgreSQL grants |
| Sensitive query result rows never persisted to DB | `query_run_service.py` |
| Sensitive query columns need human approval before execution | `validator.py`, approve/reject endpoints |
| Reviewer cannot approve their own queries | `approvals.py` (403 check) |
| Admin cannot change their own role or deactivate the last active admin | `user_service.py` row-locked guard |
| `ai/` never imports from `backend/` | Architecture rule; validator + engine injected as dependencies |
| All passwords hashed with Argon2id | `auth/hashing.py` |
| JWT tokens in HTTP-only SameSite cookies | `auth/tokens.py` |
| CSRF check on all mutating methods | `main.py` middleware |
| Re-validation of stored SQL required before resuming after approval | `query_run_service.py` resume path |
