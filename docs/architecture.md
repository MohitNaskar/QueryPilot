# Architecture

> **Status.** Built on the backend: the FastAPI app, PostgreSQL with the read-only role, authentication and administration (`/auth`, `/admin`), the **SQL validator** with `POST /query/validate` (see [SQL validation](#sql-validation)), and the **agent** in `ai/` (see [The agent](#the-agent-ai)), which can be called from Python but has no API route yet. Not built yet: approvals and the executor as a separate service. The frontend is a complete prototype that runs on in-memory mock services behind typed interfaces (`AuthService`, `QueryService`, `ProfileService`, `AdminService`) and is not connected to the backend yet. The frontend is never a security boundary.

## Layers

| Layer                                                | Responsibility                                                                                                                                           |
| ---------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Frontend (`frontend/`)                               | UI only; talks to the API over HTTP. No DB or LLM access.                                                                                                |
| API (`backend/app/api`)                              | Thin HTTP routes, request/response schemas, no business logic.                                                                                           |
| Agent orchestration (`ai/`)                          | **Built (not yet reachable from an API route).** The Gemini model cascade, the schema description and the LangGraph workflow: schema context → SQL generation → validation → read-only execution → retry/explain. A top-level package next to `backend/` and `frontend/`, called only through `backend/app/services/query_service.py`. |
| SQL validation / security (`backend/app/security`)   | Deterministic SQLGlot-based checks: single SELECT statement, table allow-list, no DDL/DML, dangerous-function deny-list, sensitive-column and cost flags, enforced row limit. **Built**, see below. |
| Database access (`backend/app/database`, `services`) | The only code that runs SQL. Uses a read-only role, statement timeouts, row limits, parameterized queries.                                               |
| Persistence (`models`)                               | Query history and audit trail (no passwords, API keys, or secrets).                                                                                      |

## Principles

- LLM-generated SQL is never executed directly; it must pass validation first.
- Generation, validation, and execution are separate components.
- Only explicitly authorized read-only operations are allowed.
- Prompts are never a security boundary; enforcement is in code and database permissions (read-only role).
- Limits, timeouts, and human approval for expensive/sensitive queries are planned.

## SQL validation

`validate(sql)` in [backend/app/security/validator.py](../backend/app/security/validator.py) is a pure function: no database, no network, no side effects. It is the **only** gate between a candidate SQL string and the database, and it sits between the agent (which writes SQL) and the executor (which will run it):

```
agent ──candidate SQL──▶ validate() ──ValidationResult──▶ approval? ──▶ executor ──▶ PostgreSQL (read-only role)
```

The executor (a later step) must run only SQL that came back from `validate()` with `valid=True`, and must run `result.sql` (the rewritten query), never the text it was given. All allow-lists, deny-lists and thresholds live in [policy.py](../backend/app/security/policy.py); a test fails if they drift from the database models.

**Pipeline** (each blocking check stops at the first failure):

| # | Check | Notes |
|---|---|---|
| 1-2 | Parse with SQLGlot (PostgreSQL dialect); exactly one statement | A trailing `;` is fine. Over 8,000 characters, NUL bytes and unparseable input are refused |
| 3 | A `SELECT` (or `UNION`/`INTERSECT`/`EXCEPT` of selects) | `INSERT`, `UPDATE`, `DELETE`, DDL, `VALUES`, ... are refused |
| 4-6 | No `SELECT INTO`, no data-modifying or recursive CTEs, no `SET`/`RESET`/`SHOW`/`COPY`/`CALL`/`EXPLAIN`/transactions | |
| 7 | No dangerous functions | Denied by name and by family (`pg_*`, `lo_*`, `dblink*`, `*_to_xml`, `set_config`, `nextval`, ...) |
| 8 | No `FOR UPDATE` / `FOR SHARE` | |
| 9-10 | Every table is one of the 12 company tables; schema is `public` or absent; no system schemas | CTE names are resolved per query scope, so a CTE can never hide a real table. Table functions are refused |
| 11 | Sensitive columns (non-blocking) | `customers.full_name/email/phone`, `suppliers.contact_email`, `products.cost_price`, including `SELECT *`, `c.*` and whole-row references such as `row_to_json(c)`. Sets `needs_approval` |
| 12 | Cost heuristic (non-blocking) | Estimated rows scanned from table sizes, joins and cross joins; at 500,000 rows or more than 4 joins sets `needs_approval` |
| 13 | Row limit | A plain integer `LIMIT` of at most 1,000 is enforced on the **outermost** query (added or reduced). Comments are removed |
| - | Re-verification | The rewritten SQL is parsed and checked again before it is returned |

Principles: **fail closed** (any internal error is a rejection), allow-lists over deny-lists, and the validator never trusts the original text: the executor runs the rewritten SQL only.

### Two independent layers

The validator and the database role are separate defences, and neither relies on the other:

- The `querypilot_reader` role can only `SELECT` from the 12 tables. A `DELETE` or a read of `pg_authid` that somehow got past the validator is still refused by PostgreSQL (`tests/security/test_execute.py` proves this).
- The validator adds what grants cannot: early, explainable rejections, the row cap, and the approval flags.
- There is one gap grants cannot close: a plain `SELECT` can change the session's own settings (`SELECT set_config('statement_timeout', '0', false)` removes the 10 s timeout and the read-only default). The validator refuses `set_config` and every `SET`/`RESET`; the executor must also set the timeout and read-only mode itself on every connection.

The validator is a **filter, not a sandbox**: it parses SQL the way SQLGlot does, which can differ from PostgreSQL in rare edge cases. That is why the rewritten SQL is what runs and why the database role must stay strict.

### API

`POST /query/validate` (any signed-in, active role) takes `{"sql": "..."}` (1 to 8,000 characters) and always answers `200` with `{valid, sql, errors, warnings, sensitive_columns, needs_approval, cost_estimate}`. An invalid query is a normal result, not an error; `422` only means a malformed request body. It does not run the query.

## The agent (`ai/`)

[ai/](../ai/README.md) holds everything that talks to the model. It is a sibling of `backend/` and uses the same virtual environment.

**Direction of dependencies.** The backend imports from `ai/`; `ai/` never imports from `backend/` (a test enforces this). Everything it needs is **injected** by [query_service.py](../backend/app/services/query_service.py): the validator, the read-only engine, the schema metadata and policy values, and the API key.

**`ai/` never connects to the database directly.** It receives an engine and uses it only inside the execute step. It holds no password, reads no settings and creates no engine of its own.

```mermaid
flowchart LR
    SVC[query_service.py<br/>backend wiring] -->|llm, validator, engine, schema| AG
    subgraph AI[ai/ package]
        AG[LangGraph agent] --> LLM[Gemini cascade]
    end
    AG -->|candidate SQL| VAL[SQL validator<br/>backend/app/security]
    VAL -->|rewritten SQL| AG
    AG -->|rewritten SQL| ENG[Injected read-only engine]
    ENG --> PG[(PostgreSQL<br/>querypilot_reader)]
```

Flow: the model writes SQL, the validator decides, and only the validator's rewritten SQL runs, in a read-only transaction with a statement timeout set **per transaction** (`SET TRANSACTION READ ONLY`, `SET LOCAL statement_timeout`), never relying on role defaults. Rejections and database errors go back to the model for up to two retries. A query that needs approval stops the run (`awaiting_approval`) before anything is executed.

**What leaves the system.** The model sees the question, the schema description and, to write the one-sentence finding, the first five result rows of an already-validated query (configurable, `0` sends none). Sensitive queries do not execute without approval, so their rows are not sent to the model. (After a reviewer approves one, its rows are run and stored, see below.)

## Persistence, history and approvals

[query_service.py](../backend/app/services/query_service.py) wraps the agent and saves every run in the application database (`querypilot`, migration `0002`): `query_runs` (the question, status, finding, chart, result rows, trail), `query_attempts` (each SQL attempt, upserted by run and attempt number) and `query_approvals` (one per parked run, with the reviewer's decision). Every finished run writes one `query.completed` audit entry; its `meta` holds the question, status, SQL, row count and duration, **never result rows**.

| Route | Who | Notes |
|---|---|---|
| `POST /query/ask` | analyst, reviewer (not admin) | 10 per minute per IP. Waits up to 25 s, see below |
| `GET /query/history` | analyst, reviewer | Own runs only, newest first, `status`, `search`, `limit`, `offset` |
| `GET /query/{run_id}` | owner or any reviewer | A non-owner analyst and admins get 403 |
| `GET /approvals`, `POST /approvals/{run_id}/approve`, `/reject` | reviewer only | Reject needs a reason of 10 to 500 characters |
| `GET /audit` | reviewer (query entries only), admin (all) | `action` (family or exact), `search`, paging |

**Approval resumption.** A run that needs approval is parked: its whole agent state is saved in `query_runs.saved_state` and the run is `awaiting_approval`. Approving loads that state, sets `approval_granted` and `skip_to_execution`, and runs the same graph again; the generate and validate steps return immediately and only the execute step does the work, so the model is not asked again. `saved_state` is cleared as soon as a run finishes (or is rejected).

What protects the approval:

- The approval row is locked (`SELECT ... FOR UPDATE`), so two reviewers approving at once give one `200` and one `409`. The decision is committed **before** the agent runs, so no lock is held during the run.
- A reviewer cannot decide their own query (403). This is checked on the server, not only in the UI.
- The stored SQL is **validated again** at approval time and must equal the SQL the reviewer was shown (the last attempt). If not, the run is blocked and the agent is not resumed. The run's `run_id` and `user_id` are taken from the database row, never from the stored state.
- If the resumed execution fails, the run is `failed` but the decision stays recorded.

**The 25-second guard.** A run can take minutes in the worst case (three attempts, each possibly several Gemini calls of up to 30 s), and a host's proxy may cut a request at about 30 s. `POST /query/ask` therefore starts the run on a worker thread and waits at most 25 s. If it finishes, the answer is `200`. If not, the answer is `202` with the run as `running`; the worker keeps going and saves the outcome, and the client polls `GET /query/{run_id}`. Known limits: the workers are threads inside one process (4 at a time), so a restart leaves such runs `running` with no cleanup yet; there is no cancel endpoint; and the approve endpoint resumes the agent inside the request (no 202).

**Privacy.** A query that reads sensitive columns only runs after approval, and then its rows **are stored** in `query_runs.rows` so the requester can open the answer. They are readable by the requester and by reviewers through `GET /query/{run_id}`. A retention policy for stored rows is still open.

## Diagram

```mermaid
flowchart LR
    UI[React Frontend] --> API[FastAPI Routes]
    API --> SVC[Services]
    SVC --> AG[LangGraph Agent]
    AG -->|prompt| LLM[Gemini API]
    AG -->|candidate SQL| VAL[SQL Validator<br/>SQLGlot + policy]
    VAL -->|approved SQL| APPR{Expensive or<br/>sensitive?}
    APPR -->|yes| HUM[Human approval]
    APPR -->|no| EXE[Read-only Executor]
    HUM --> EXE
    EXE --> PG[(PostgreSQL<br/>read-only role)]
    EXE -->|errors| AG
    SVC --> AUD[(Audit / History)]
```
