# ai/ — the QueryPilot agent

This package turns a natural-language question into a checked, read-only SQL query and a result. It holds
the Gemini model cascade, the schema description given to the model, and the LangGraph agent.

## What it does

```
question → build schema context → generate SQL (Gemini) → validate → execute (read-only) → format
                                        ▲                     │            │
                                        └────── retry ────────┴────────────┘   (up to 2 retries)
```

| Step | What happens |
|---|---|
| `build_context` | Describes the 12 company tables, their keys, allowed values, sensitive columns and the business definitions (including "last quarter" computed from today's date) |
| `generate` | Asks Gemini for one SELECT inside a ```` ```sql ```` block. On a retry the model is shown its previous SQL and the error |
| `validate` | The injected validator (the backend's `validate()`) decides. Its rewritten SQL, never the model's text, is what runs |
| `execute` | Runs the rewritten SQL with `SET TRANSACTION READ ONLY` and `SET LOCAL statement_timeout` on the reader engine, then reads at most 1,000 rows |
| `format` | One extra model call writes a one-sentence finding; the chart type is chosen from the shape of the result by fixed rules, not by the model |

Final statuses: `success`, `retried` (more than one attempt was needed), `awaiting_approval` (valid but it
reads sensitive columns or is expensive: it is **not** run), `blocked` (a policy rule refused it),
`failed` (no usable SQL, or the database kept refusing it), `timed_out`, `no_rows`.

## What it does not do

- It does not open database connections, hold passwords or read settings. The backend passes in the engine,
  the validator, the schema metadata, the policy values and the API key
  ([backend/app/services/query_service.py](../backend/app/services/query_service.py) is the one place that
  does this). `backend/tests/agent/test_isolation.py` fails if `ai/` ever imports from `backend/`.
- It does not trust the model. Generated SQL runs only after the validator approves it, the database role
  (`querypilot_reader`) is a second, independent barrier, and the prompt is not a security boundary.
- It does not approve queries, store history or write the audit log: the backend does (see
  [docs/architecture.md](../docs/architecture.md#persistence-history-and-approvals)). `awaiting_approval` stops
  the run with everything a reviewer needs in the state; the backend saves that state and, once a reviewer
  approves, runs the graph again with `approval_granted` and `skip_to_execution` set, which makes the generate
  and validate steps return immediately so only the execute step runs.
- It has no checkpointing of its own: the graph is compiled without persistence.

## The model cascade ([llm.py](llm.py))

`build_llm(api_key)` returns the first model with the other nine as fallbacks (`with_fallbacks`):

`gemini-3.8-flash`, `gemini-3.7-flash`, `gemini-3.6-flash`, `gemini-3.5-flash`, `gemini-3.5-flash-lite`,
`gemini-3.1-flash-lite`, `gemini-3-flash-preview`, `gemini-2.5-flash`, `gemini-2.5-flash-lite`, `gemini-2.5-pro`

The list and its order are fixed. Every model is created with **`max_retries=0`** and `timeout=30`: when a
model is rate limited, out of quota or unavailable, retrying the same model only adds waiting time, so the
call moves straight to the next one. Any exception triggers the fallback. If every model fails the run
ends as `failed` with a generic message (the provider's error text is never passed on).

Worst case, ten models that each time out would take about five minutes. Models that do not exist (the list
is as specified, and some names may not be available to your key) fail fast and are skipped.

## Using it

```python
from app.services.query_service import run_agent   # from backend/, with GOOGLE_API_KEY set
state = run_agent("Which carrier delivers late most often?", run_id="r1", user_id=1)
state["status"], state["finding"], state["rows"], state["chart_spec"], state["trail"]
```

`run_agent` returns the final `AgentState` ([agent/state.py](agent/state.py)): the attempts (each with the
model's SQL, the validator's rewrite, any errors), the result rows and columns, a chart spec shaped like the
frontend's `ChartSpec`, and the query trail (`generated`, `validated`, `approved` when required, `executed`).

## Privacy: what is sent to Google

Per run, Gemini receives the question, the schema description (table and column names, no data) and, for
the one-sentence finding, **the first five result rows** of a query that has already passed validation.
Queries that read sensitive columns never execute without approval, so their rows are not sent. Pass
`finding_sample_rows=0` to `create_agent` to send no rows at all. The frontend's Privacy page currently says
only that questions and schema details are sent; it needs updating before real data is used.

## Tests

```bash
cd backend
pytest tests/agent/test_nodes.py tests/agent/test_graph.py   # no database, no API key
pytest tests/agent                                           # also needs PostgreSQL (see docs/database.md)
GOOGLE_API_KEY=... pytest tests/agent/test_integration.py -v # live Gemini + PostgreSQL, skipped without a key
```

`test_execute_postgres.py` runs the real validator and the real reader engine with a scripted model, so
the whole graph is checked end to end without a key. `test_integration.py` asks real Gemini five of the
reference questions from `backend/data/test_questions.md` (an aggregation, joins, a count, and Q15, which
must stop at `awaiting_approval`). Gemini's SQL varies, so it checks the answer's first row and the status,
not the SQL text.
