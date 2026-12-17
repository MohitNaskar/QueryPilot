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
# create a root .env first (variables listed in database.md#configuration)
docker compose up -d
```

`POSTGRES_PASSWORD` is required by Compose. The full database workflow (roles, migrations, loading, tests) is in [database.md](database.md).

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
