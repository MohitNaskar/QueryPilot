# Development

## Environment

- Python 3.11+ in a root-level `.venv` (not committed)
- Node.js 20.19+/22+, npm
- Docker for local PostgreSQL

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements.txt
(cd frontend && npm install)
# create a root .env first (variables listed in database.md#configuration and below)
docker compose up -d
```

`POSTGRES_PASSWORD` is required by Compose. The full database workflow (roles, migrations, loading, tests) is in [database.md](database.md).

## Authentication backend

Accounts, sessions and the audit log live in the **application database** (`querypilot`), which has its
own Alembic environment (`app_alembic.ini`, `app_migrations/`). The company database (`shop_analytics`)
keeps `alembic.ini` and `migrations/`; the two never share migrations.

```bash
cd backend
python -m app.database.provision          # roles and databases (once, safe to repeat)
alembic -c app_alembic.ini upgrade head   # users, refresh_tokens, audit_logs  (querypilot)
alembic -c app_alembic.ini downgrade base # remove them again
python -m app.auth.seed                   # create the first admin (safe to repeat)
```

New environment variables (all loaded by `app/core/config.py`; put them in `.env`, never in code):

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Signs access tokens. **Required**, at least 32 characters. Generate with `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `SEED_ADMIN_NAME`, `SEED_ADMIN_EMAIL`, `SEED_ADMIN_PASSWORD` | The first administrator, read only by `python -m app.auth.seed` (password: 10+ characters with a letter and a digit). Remove the password from `.env` afterwards |
| `ACCESS_TOKEN_EXPIRE_MINUTES` (30), `REFRESH_TOKEN_EXPIRE_DAYS` (7), `JWT_ALGORITHM` (HS256) | Optional token lifetimes |
| `RATE_LIMIT_ENABLED` (true) | Optional switch for login/signup rate limiting |
| `FRONTEND_URL` | The exact frontend origin. Used for CORS (with credentials) and for the `Origin` check on state-changing requests |
| `DATABASE_URL` | Optional full URL of the application database. When empty, the owner role and `APP_DB_NAME` are used |

### Endpoints

| Endpoint | Who | Notes |
|---|---|---|
| `POST /auth/signup` | anyone (5/min per IP) | Creates a `pending` account. No role can be sent |
| `POST /auth/login` | anyone (10/min per IP) | Wrong email and wrong password give the same 401. Pending, rejected and deactivated accounts get a 403 with their own message, only after the password was correct |
| `POST /auth/refresh` | refresh cookie | Rotates the refresh token; a used token returns 401 |
| `POST /auth/logout`, `GET /auth/me`, `POST /auth/change-password` | signed in | Logout and a password change end every other session |
| `GET /admin/users`, `POST /admin/users/{id}/approve`, `/reject`, `/reactivate`, `/deactivate`, `PATCH /admin/users/{id}/role` | active admin | Every change writes an audit entry in the same transaction |
| `POST /query/validate` | any active role | Checks a SQL string without running it. Always `200`; `valid=false` carries the reasons. See [architecture.md](architecture.md#sql-validation) |
| `POST /query/ask`, `GET /query/history`, `GET /query/{run_id}` | analyst, reviewer | Ask a question (`200`, or `202` with a `running` run to poll after 25 s), list own questions, open one run |
| `GET /approvals`, `POST /approvals/{run_id}/approve`, `/reject` | reviewer | Decide queries that need approval. Never your own. See [architecture.md](architecture.md#persistence-history-and-approvals) |
| `GET /audit` | reviewer (query entries), admin (all) | Filters `action`, `search`, `limit`, `offset` |

Swagger lists all of them at `/docs`.

`cd backend && pytest tests/security/test_validator.py tests/security/test_policy.py` runs the validator unit tests with **no database**; `tests/security/test_execute.py` needs the running PostgreSQL.

### The agent

The agent lives in the top-level [ai/](../ai/README.md) folder and uses the same virtual environment (no extra install: LangGraph and the Gemini client are already in `requirements.txt`). `pytest.ini` puts the repository root on the path, and `backend/app/services/query_service.py` does the same for processes started from `backend/`.

```bash
cd backend
pytest tests/agent/test_nodes.py tests/agent/test_graph.py   # no database, no API key
pytest tests/agent                                           # with PostgreSQL running; the live test skips without a key
GOOGLE_API_KEY=... pytest tests/agent/test_integration.py -v # live Gemini + PostgreSQL
```

To try the agent from a Python shell (set `GOOGLE_API_KEY` in `.env`, with the database running and loaded). `run_agent` runs the graph and saves nothing; the API (`POST /query/ask`) uses `run_query`, which also saves the run, its attempts and an audit entry:

```python
from app.services.query_service import run_agent
state = run_agent("Which carrier delivers late most often?", run_id="demo", user_id=1)
print(state["status"], state["finding"])
```

### Cookies

Sessions use two `HttpOnly` cookies: `access_token` (30 minutes, path `/`) and `refresh_token` (7 days,
path `/auth/refresh` only). Only a SHA-256 digest of the refresh token is stored.

- **Production** (`APP_ENV` is not `development`): `Secure; SameSite=None`, so the frontend and the API can
  be on different sites. This **requires HTTPS** on both.
- **Local development** (`APP_ENV=development`, plain HTTP): `SameSite=Lax` without `Secure`, which works
  between `http://localhost:5173` and `http://localhost:8000`. The cookie helpers in `app/auth/tokens.py`
  switch automatically.
- Because `SameSite=None` cookies travel with cross-site requests, the API also refuses any POST, PUT, PATCH
  or DELETE whose `Origin` header is not `FRONTEND_URL`.

### Rules the server enforces

Role and status are read from the database on every request, so deactivation and role changes take effect
immediately even though the access token is still valid for up to 30 minutes. An admin cannot change their own
role or deactivate themselves, the last active admin cannot be deactivated or demoted (row-locked, so two
admins cannot remove each other at the same moment), approval can only assign `analyst` or `reviewer`, and
only a `pending` request can be approved or rejected.

### Tests

`cd backend && pytest tests/auth tests/query tests/approvals tests/audit` runs against real PostgreSQL in a throwaway database
(`querypilot_auth_test`) that is created, migrated and dropped by the tests (fixtures in `tests/conftest.py`), so your real `querypilot`
data is never touched. The query, approval and audit tests use a keyword-driven fake agent (`tests/fakes.py`); `tests/approvals/test_end_to_end.py`
runs the real graph, validator and read-only database with a mock model. The hashing and token tests need no database. As with `tests/db`, the tests are skipped
when PostgreSQL is unreachable unless `REQUIRE_DB_TESTS=1`.

## Run

```bash
# backend (from backend/)
uvicorn app.main:app --reload
# frontend (from frontend/)
npm run dev
```

Swagger UI: http://localhost:8000/docs

## Test and lint

```bash
cd backend && pytest
cd frontend && npm run lint && npm run typecheck && npm run format:check && npm run build
```

## Frontend notes

- **Mock services.** All data goes through typed interfaces in `frontend/src/services/`
  (`AuthService`, `QueryService`, `ProfileService`, `AdminService`). The mock implementations in
  `services/mock/` keep data in memory, so it resets on page reload. Replace the exports in
  `services/index.ts` with FastAPI clients later; components do not change.
- **What is mocked.** Sign-in and sign-up, the account directory, every answer (canned scenarios,
  no AI model), history, the audit log, approvals, administration, profile saving, password change
  and the contact form. Preferences (time zone, date format) are kept in this browser's
  `localStorage`; nothing secret is ever stored there. A password given at sign-up is kept only as
  a salted SHA-256 digest in memory so the demo can recognise it; a real backend uses Argon2 or
  bcrypt.
- **Roles.** `analyst` and `reviewer` run queries (a reviewer cannot approve their own). `admin`
  manages accounts and reads the audit log and does not run or approve queries. Access rules
  live in `lib/access.ts` and drive both the navbar and the route guards.
- **Access requests.** `/signup` has no role field. New accounts are `pending` with no role. After
  correct credentials, pending, rejected and deactivated accounts get their own message and no
  session; wrong credentials always get one generic message.
- **Administration (`/admin/users`).** Approve with a role, reject with a reason, change role,
  deactivate and reactivate. The mock enforces that an admin cannot change their own role and that
  the last active admin cannot be deactivated, and it records each action in the audit log. The
  real server must enforce the same rules on every request.
- **Charts.** An answer carries a `ChartSpec` of kind `bar`, `line` or `number`, or none (table
  only). Axes are titled with units and the results table is always shown.
- **Demo accounts and controls.** The Login page lists the demo analyst, reviewer and admin, plus
  accounts that show the pending, rejected and deactivated messages. The "Demo controls" dock at
  the bottom triggers every Ask state, expires the session, switches between roles and makes the
  next contact message or settings save fail. The page reserves the dock's height (the
  `--dock-h` CSS variable), and the Ask question bar sticks above it, so it never covers content.
  Set `VITE_DEMO_CONTROLS=false` to hide it.
- **Profile settings (`/settings`).** The `ProfileUpdate` type contains only the display name and
  preferences, so the UI cannot ask to change email or role. The backend must still ignore those
  fields if a client sends them. Leaving with unsaved changes asks for confirmation.
- **Colours.** Theme tokens live in `src/index.css`. Muted Forest Sage is never used behind small
  text; the light `sage-tint` is used for panels and table headers, and `sage-deep` (sage darkened
  toward Forest Ink) for the footer. Contrast ratios are noted next to the tokens.
- **Not a security boundary.** Route guards and hidden links only improve navigation. The backend
  must add real authentication, password hashing, secure session cookies, rate limiting and a
  role and data-ownership check on every request.
- **TypeScript is strict** and ESLint uses the React Hooks rules, so `npm run lint` and
  `npm run typecheck` must both pass before a build.

## Workflow

1. Branch from `main`; keep changes small and focused.
2. Add tests with backend changes (`backend/tests`).
3. Run backend tests and frontend lint/build before committing.
4. Never commit `.env` files or secrets; update `.env.example` when adding settings (and `core/config.py`).
5. Keep layers separate: routes ↔ services ↔ agents ↔ security ↔ database (see [architecture.md](architecture.md)).
