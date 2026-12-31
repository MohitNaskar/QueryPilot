# QueryPilot

A secure, agentic Text-to-SQL data analyst. Ask questions about a relational database in natural language and (eventually) get validated, read-only SQL, results, charts, and explanations.

> **Status: authentication, SQL validation, an AI agent, query history, approvals and an audit API on the backend, plus a complete frontend prototype on mock data.** The FastAPI app has account, session and administration endpoints (`/auth/*`, `/admin/*`) backed by PostgreSQL, a SQL validator (`POST /query/validate`), and a LangGraph agent in `ai/` behind `POST /query/ask` (needs a `GOOGLE_API_KEY`), saved query history, reviewer approvals (`/approvals`) and an audit API (`/audit`). The React frontend is not connected to the backend: every screen still runs on in-memory mock services. See [What is built and what is mocked](#what-is-built-and-what-is-mocked).

## What is built and what is mocked

| Area | Built | Still mocked or not built |
| --- | --- | --- |
| Frontend screens | Login, Request access, Ask, Schema explorer, History, Audit log, Approvals, Users (admin), Profile settings, How it works, Terms, Privacy, Contact | Terms and Privacy text are draft placeholders that need legal review |
| Access requests | `/signup` (name, work email, password, reason; no role choice) and a "Waiting for admin approval" screen. After correct credentials, pending, rejected and deactivated accounts each get a clear message and cannot enter the app | The mock keeps a salted digest of a new password in memory only, so the demo can tell a correct password from a wrong one. A real backend uses Argon2 or bcrypt and sends the request to a real administrator |
| Administration | Admin role. Users page with Pending requests and All users tabs, search, role and status filters. Approve with a role (analyst or reviewer), reject with a reason, change role, deactivate and reactivate, all with confirmation. An admin cannot change their own role or deactivate the last active admin. Every action is written to the audit log. Admins do not run or approve queries | Rules are enforced by the mock service. The real server must enforce them on every request |
| Ask | Question input, finding, charts, results table, copyable SQL, query trail, all states (empty, in progress with Cancel, success, retried, waiting for approval, rejected, blocked, failed, timed out, no rows). Reviewers cannot approve their own queries | Answers come from canned scenarios. There is no AI model, so unknown questions get the closest example, with a DEMO note |
| Charts | Line for trends, bar for category comparisons, a large number for one value, and table-only when a chart would not help. Axes are titled with units and the data table is always shown | Chart choice comes from the mock scenario. A real backend would pick the chart type |
| Auth and roles | Login with validation, session-expired and signed-out states, return to the requested page (only if the role may open it), role-based navigation, per-role route guards, "no access" pages | Sign-in is a mock with public demo accounts. Guards and hidden links are **not** security |
| Profile settings | Display name, read-only email and role, time zone and date format (applied wherever dates appear), password form with validation, unsaved-changes warning | Saving is mocked. The password is never changed, stored or logged |
| Data | Typed service layer (`AuthService`, `QueryService`, `ProfileService`, `AdminService`) with in-memory mocks | All data resets on reload. A FastAPI client replaces the mocks later without changing components |
| Backend | App factory, CORS (with credentials), `/`, `/health`, Pydantic settings, PostgreSQL 16 in Docker Compose with two databases (`shop_analytics`, `querypilot`), SQLAlchemy models and Alembic migrations for the 12 company tables, idempotent provisioning, transactional CSV loader, a SELECT-only `querypilot_reader` role, **authentication and administration API** (`/auth/*`, `/admin/*`: signup, login, refresh-token rotation, logout, change password, approve/reject/role/deactivate/reactivate; Argon2id hashing, JWT in `HttpOnly` cookies, rate limiting, role checks on every request, audit log), its own migration for the application database, first-admin seed script, **SQL validator** (`POST /query/validate`: single `SELECT` only, 12-table allow-list, no DDL/DML/session control, dangerous-function deny-list, sensitive-column and cost flags for approval, enforced 1,000-row `LIMIT`), the **agent** in [ai/](ai/README.md) (a LangGraph workflow: schema context, Gemini SQL generation with a 10-model fallback cascade, validation, read-only execution with a per-transaction timeout, up to 2 retries with the error fed back, a one-sentence finding and a rule-based chart choice; stops at `awaiting_approval` for sensitive or expensive queries), **persistence and approvals** (`POST /query/ask`, `GET /query/history`, `GET /query/{run_id}`; `GET /approvals`, `POST /approvals/{run_id}/approve` and `/reject`; `GET /audit`: every run, SQL attempt and decision is saved, an approved query resumes from its saved state, reviewers cannot decide their own queries, reviewers see query audit entries and admins see all), database, authentication, validator, agent and approval tests | `POST /query/ask` waits up to 25 seconds and then answers `202` with a `running` run to poll. There is no cancel endpoint, and runs left `running` by a server restart are not cleaned up. The frontend still uses mock services and is **not yet connected** to these endpoints. Live Gemini tests need a key |

The frontend is never a security boundary. The backend phase must add real authentication, password hashing, secure session cookies, rate limiting, and a role and data-ownership check on every API request.

### Demo accounts

Live app: https://query-pilot-one.vercel.app

| Role | Email | Password |
| --- | --- | --- |
| Reviewer | `sarah.reviewer@querypilot.com` | `Reviewer$Qp2025` |
| Reviewer | `james.reviewer@querypilot.com` | `Reviewer$Qp2025` |
| Analyst | `emily.analyst@querypilot.com` | `Analyst$Qp2025` |
| Analyst | `david.analyst@querypilot.com` | `Analyst$Qp2025` |

Every local mock account uses the password `demo-password`.

| Account | Email | What it shows |
| --- | --- | --- |
| Analyst | `analyst@demo.querypilot.test` | Ask, Schema, History |
| Reviewer | `reviewer@demo.querypilot.test` | Also Audit log and Approvals |
| Admin | `admin@demo.querypilot.test` | Users and Audit log |
| Pending | `pending@demo.querypilot.test` | "Waiting for admin approval", no access |
| Rejected | `rejected@demo.querypilot.test` | Rejection message with the reason, no access |
| Deactivated | `deactivated@demo.querypilot.test` | Deactivation message, no access |

The **Demo controls** dock at the bottom of every page triggers each Ask state, expires the session, switches between the three roles and makes the next contact or settings save fail. It reserves its own space, so it never covers content. Set `VITE_DEMO_CONTROLS=false` to hide it.

## Problem statement

Business users need answers from relational data without writing SQL, but naively executing LLM-generated SQL is unsafe (data modification, leakage, runaway queries). QueryPilot aims to make natural-language analytics safe by treating all generated SQL as untrusted input that must pass deterministic validation before it touches the database.

## Planned features (backend not yet implemented)

The frontend already shows each of these on mock data. The real behaviour is not built.

- Schema and relationship understanding
- Natural language → SQL generation
- SQL validation before execution (SQLGlot) with read-only, allow-listed access
- Self-correcting retries when execution fails
- Charts and result explanations
- Query history and audit logs (no secrets stored)
- Human approval for expensive or sensitive queries
- Query limits and timeouts

## Technology stack

| Layer    | Technology                                                                            |
| -------- | ------------------------------------------------------------------------------------- |
| Backend  | Python 3.11+, FastAPI, Uvicorn, LangGraph, Google Gemini, SQLAlchemy 2.x, SQLGlot, Pydantic |
| Database | PostgreSQL (psycopg 3)                                                                |
| Frontend | React, Vite, TypeScript, Tailwind CSS, ESLint, Prettier                               |
| Tooling  | Git, venv + pip, pytest, Docker Compose                                               |

## High-level architecture

Frontend → API routes → agent orchestration (LangGraph) → SQL validation → database access (read-only) → PostgreSQL. See [docs/architecture.md](docs/architecture.md).

## Repository structure

```
QueryPilot/
├── backend/
│   ├── app/
│   │   ├── main.py          # FastAPI app factory, CORS, rate limiter, Origin check
│   │   ├── api/routes/      # HTTP routes (thin): auth.py, admin.py
│   │   ├── auth/            # Argon2id hashing, JWT and cookies, dependencies, seed script
│   │   ├── core/config.py   # Pydantic Settings
│   │   ├── database/        # engines, Base, provisioning, CSV loader
│   │   ├── models/          # SQLAlchemy models (analytics.py = company tables, app.py = users, tokens, audit log)
│   │   ├── schemas/         # Pydantic request/response models
│   │   ├── services/        # user_service, audit_service, query_service (the only importer of ai/)
│   │   ├── agents/          # LangGraph orchestration (future)
│   │   ├── security/        # SQL validator: policy.py (allow-lists), validator.py, cost.py
│   │   └── utils/
│   ├── migrations/          # Alembic for shop_analytics (alembic.ini)
│   ├── app_migrations/      # Alembic for the querypilot application database (app_alembic.ini)
│   ├── data/                # fake sample company data: generator, validator, CSVs (git-ignored), test questions
│   ├── tests/               # tests/db, tests/auth, tests/security and tests/agent (several have pure unit tests)
│   ├── requirements.txt
│   └── .env.example
├── ai/                      # the agent: Gemini cascade, schema context, LangGraph graph (never imports backend/)
├── frontend/                # React + Vite + TS + Tailwind (mock-data prototype)
│   └── src/
│       ├── app/             # router, auth and preferences providers, route guard
│       ├── components/      # layout (navbar, footer, demo dock) and ui primitives
│       ├── features/        # ask, schema, history, audit, approvals, settings, auth
│       ├── pages/           # how it works, terms, privacy, contact
│       ├── services/        # typed service interfaces and mock/ implementations
│       └── hooks/ lib/      # focus trap, dismiss, formatting, access rules
├── docs/                    # architecture.md, development.md, database.md
├── scripts/
├── docker-compose.yml
└── .env.example
```

## Prerequisites

- Python 3.11+
- Node.js 20.19+ (or 22+) and npm
- Docker (with Compose v2)
- Git

## Setup

All commands are run from the repository root unless noted.

### 1. Python virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Backend dependencies

```bash
pip install -r backend/requirements.txt
```

### 3. Frontend dependencies

```bash
cd frontend && npm install
```

### 4. Environment variables

Create a git-ignored `.env` in the repository root with the variables listed in [docs/database.md](docs/database.md#configuration) (application settings, the PostgreSQL admin account and the owner and read-only database roles). Generate each password with `python -c "import secrets; print(secrets.token_urlsafe(24))"`, and also set `SECRET_KEY` and `GOOGLE_API_KEY`. Settings are loaded by [backend/app/core/config.py](backend/app/core/config.py). The `.env.example` files are not in the repository yet (see Open issues in the docs).

### 5. PostgreSQL, schema and sample data

```bash
docker compose up -d                       # start PostgreSQL 16 (data persists in the querypilot_pgdata volume)
docker compose ps                          # wait for "healthy"
python backend/data/generate_data.py       # sample CSVs (skip if backend/data/csv/ exists)
python backend/data/validate_data.py
cd backend
python -m app.database.provision           # roles and the two databases; safe to repeat
alembic upgrade head                       # create the 12 shop_analytics tables
alembic -c app_alembic.ini upgrade head    # create users, refresh_tokens, audit_logs in querypilot
python -m app.database.loader              # load the CSVs; safe to repeat
python -m app.auth.seed                    # first admin from SEED_ADMIN_* (see docs/development.md)
pytest                                     # database and auth tests need the running server
docker compose down                        # stop (keeps data); add -v to DELETE the data volume
```

Two databases are created: `shop_analytics` (company data) and `querypilot` (accounts, sessions and the account audit log). Queries
will run as the `querypilot_reader` role, which can only `SELECT` from the 12 company tables. The port is bound
to `127.0.0.1` only. Full details: [docs/database.md](docs/database.md) and [docs/development.md](docs/development.md#authentication-backend).

## Running

Backend (from `backend/`, venv active):

```bash
cd backend
uvicorn app.main:app --reload
```

Frontend (from `frontend/`):

```bash
cd frontend
npm run dev
```

- API: http://localhost:8000 — health: http://localhost:8000/health
- Swagger UI: http://localhost:8000/docs (ReDoc: `/redoc`)
- Frontend: http://localhost:5173 (sign in with a demo account above; if the port is taken, Vite
  picks the next free one and the backend CORS setting `FRONTEND_URL` must match it)

### Frontend routes

| Path | Who | Page |
| --- | --- | --- |
| `/login`, `/signup`, `/how-it-works`, `/terms`, `/privacy`, `/contact` | Public | Sign in, Request access and the footer pages |
| `/settings` | Any signed-in user | Profile settings |
| `/ask`, `/schema`, `/history`, `/history/:runId` | Analyst, reviewer | Ask, Schema explorer, History, one past answer |
| `/approvals` | Reviewer | Approvals |
| `/audit` | Reviewer, admin | Audit log (admins also see account actions) |
| `/admin/users` | Admin | Users |

Signed-out visitors are sent to Login and returned afterwards. A signed-in user who opens a page their role does not have sees "no access".

## Testing and linting

```bash
cd backend && pytest
cd frontend && npm run lint && npm run typecheck && npm run format:check && npm run build
```

The frontend has no automated tests yet; it was checked by hand in a browser at 375, 768 and 1440px.

## Roadmap

1. **Phase 1** – Project initialization (done)
2. **Phase 2** – Frontend prototype on mock data: roles, access requests, administration, charts (done)
3. Database connection, schema introspection, audit tables (done)
4. SQL validation and read-only execution layer (SQLGlot, limits, timeouts) (done)
5. LangGraph agent: generation, validation, execution, self-correction (done)
6. Query history, human-approval flow and audit API (done)
7. Connect the frontend to the real API: authentication, query history, hardening
