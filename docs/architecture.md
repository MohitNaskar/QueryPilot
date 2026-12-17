# Architecture

> This describes the **planned** design. Today only the FastAPI skeleton (`/`, `/health`), configuration and DB engine setup exist on the backend. The frontend is a complete prototype that runs on in-memory mock services behind typed interfaces (`AuthService`, `QueryService`, `ProfileService`, `AdminService`). Roles, access requests, administration, charts and approvals are all mocked in the browser. Nothing below the "Frontend" row is implemented yet, and the frontend is never a security boundary.

## Layers

| Layer                                                | Responsibility                                                                                                                                           |
| ---------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Frontend (`frontend/`)                               | UI only; talks to the API over HTTP. No DB or LLM access.                                                                                                |
| API (`backend/app/api`)                              | Thin HTTP routes, request/response schemas, no business logic.                                                                                           |
| Agent orchestration (`backend/app/agents`)           | LangGraph workflow: schema context → SQL generation → validation → execution → retry/explain. Never imported by routes' internals; invoked via services. |
| SQL validation / security (`backend/app/security`)   | Deterministic SQLGlot-based checks: single SELECT statement, table/column allow-list, no DDL/DML, row limits, cost heuristics.                           |
| Database access (`backend/app/database`, `services`) | The only code that runs SQL. Uses a read-only role, statement timeouts, row limits, parameterized queries.                                               |
| Persistence (`models`)                               | Query history and audit trail (no passwords, API keys, or secrets).                                                                                      |

## Principles

- LLM-generated SQL is never executed directly; it must pass validation first.
- Generation, validation, and execution are separate components.
- Only explicitly authorized read-only operations are allowed.
- Prompts are never a security boundary; enforcement is in code and database permissions (read-only role).
- Limits, timeouts, and human approval for expensive/sensitive queries are planned.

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
