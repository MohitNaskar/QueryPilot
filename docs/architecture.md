# Architecture

> **Status.** Built on the backend: the FastAPI app, PostgreSQL with the read-only role, authentication and administration (`/auth`, `/admin`), and the **SQL validator** with `POST /query/validate` (see [SQL validation](#sql-validation)). Not built yet: the LangGraph agent, Gemini, the executor and approvals. The frontend is a complete prototype that runs on in-memory mock services behind typed interfaces (`AuthService`, `QueryService`, `ProfileService`, `AdminService`) and is not connected to the backend yet. The frontend is never a security boundary.

## Layers

| Layer                                                | Responsibility                                                                                                                                           |
| ---------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Frontend (`frontend/`)                               | UI only; talks to the API over HTTP. No DB or LLM access.                                                                                                |
| API (`backend/app/api`)                              | Thin HTTP routes, request/response schemas, no business logic.                                                                                           |
| Agent orchestration (`backend/app/agents`)           | LangGraph workflow: schema context → SQL generation → validation → execution → retry/explain. Never imported by routes' internals; invoked via services. |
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
