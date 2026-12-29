# QueryPilot — Architecture Notes

## Reviewer approval-gate bypass

### Decision

Reviewers' own queries skip the approval gate and execute immediately. Analyst queries that touch
sensitive columns (PII — `customers.email`, `customers.full_name`, `customers.phone`,
`suppliers.contact_email`, `products.cost_price`) are held for a reviewer to approve before the
SQL runs. The intent is that a reviewer, being trusted to judge SQL, does not also need a second
reviewer to sign off on their own work.

### Implementation

`ai/agent/graph.py` — `after_validate` routes reviewer queries to `reviewer_bypass_node` instead
of `awaiting_approval_node` when the query needs approval and the caller is a reviewer.

`ai/agent/nodes.py` — `reviewer_bypass_node` sets `state["reviewer_bypassed_approval"] = True`
and records the bypass in the trail with the sensitive columns involved.

`backend/app/services/query_service.py` — `finish_run` checks the flag and writes a
`query.reviewer_bypass` audit entry (via `audit_service.QUERY_REVIEWER_BYPASS`) that records the
run ID, question, and sensitive columns. This entry is in addition to the normal
`query.completed` entry, so every bypass appears in the audit log and can be reviewed
independently.

### Why this is deliberate, not a gap

Reviewers are trusted users who assess other people's SQL before it runs. Requiring a second
reviewer for a reviewer's own query would either deadlock (reviewer A approves reviewer A's query)
or add no meaningful security (reviewer A approves reviewer B who also approves everything).

The mitigation is **audit, not prevention**: every bypass is logged with the sensitive columns
involved, so the admin can inspect reviewer query activity and detect misuse.

### Trade-offs and future options

- If the trust model changes (e.g. in a regulated environment that requires four-eyes on every PII
  query), change `after_validate` to remove the reviewer-bypass branch. The rest of the approval
  machinery remains unchanged.
- An alternative is to allow reviewers to bypass approval only for queries that do not touch PII
  columns and always require a second reviewer for PII queries. This is a one-line change in
  `after_validate`.

---

## Per-run deadline

Agent runs have a hard deadline (`settings.query_run_deadline_seconds`, default 90 s). When the
deadline fires, `_CancelCheck.__call__` returns `True`, the LangGraph graph exits to `END`, and
`execute_run` saves the run as `failed` with a user-readable message. This is defence-in-depth on
top of the 30 s per-LLM-call timeout already configured on each Gemini model in `ai/llm.py`.

---

## Analytics reader — pooler vs. direct connection

`backend/app/database/connection.py` — `get_analytics_reader_engine` detects whether the
configured URL targets a PgBouncer pooler (hostname contains `-pooler`). If so, no startup
parameters are sent (PgBouncer transaction mode rejects them). In both cases the execute node
(`ai/agent/nodes.py`) enforces `SET TRANSACTION READ ONLY`, `SET LOCAL statement_timeout`, and
`SET LOCAL TIME ZONE 'UTC'` inside the transaction, so the absence of session-level defaults for
pooler connections does not weaken the safety guarantees.
