"""A stand-in for the compiled agent graph, for tests of the API and the services.

It returns the same kind of final state the real agent does, chosen by a keyword in the question, so the
routes, persistence and approval flow can be tested without a language model. (The real graph is covered
in tests/agent and in the end-to-end approval test.)
"""

from __future__ import annotations

import copy
import dataclasses
import threading
from typing import Any

from app.security import validate

SENSITIVE_QUESTION_SQL = "SELECT id, email FROM customers"
COLUMNS = [{"key": "country", "label": "Country", "kind": "category"}, {"key": "n", "label": "Customers", "kind": "number"}]
ROWS = [{"country": "France", "n": 10}, {"country": "Germany", "n": 7}]


def _trail(approval: str = "done", executed: str = "done") -> list[dict]:
    return [
        {"id": "generated", "state": "done", "summary": "SQL generated", "details": []},
        {"id": "validated", "state": "done", "summary": "Validated", "details": []},
        {"id": "approved", "state": approval, "summary": "", "details": []},
        {"id": "executed", "state": executed, "summary": "", "details": []},
    ]


class FakeAgent:
    """Question keywords: sensitive, blocked, boom (raises), sleep (waits), execfail and resumecrash (once approved)."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.delay = 0.0
        self.release = threading.Event()  # a 'sleep' question waits for this (or the delay)
        self.release.set()

    def invoke(self, state: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(copy.deepcopy(state))
        question = state["question"].lower()
        out = copy.deepcopy(state)

        if state.get("skip_to_execution"):
            if "resumecrash" in question:
                raise RuntimeError("secret internal detail")
            if "execfail" in question:
                out.update(status="failed", error={"title": "Query failed", "message": "It could not run."})
                return out
            out.update(status="success", rows=ROWS, columns=COLUMNS, execution_ms=12, finding="Two countries.")
            out["trail"] = [{**s, "state": "done"} if s["id"] == "executed" else s for s in state["trail"]]
            return out

        if "boom" in question:
            raise RuntimeError("secret internal detail")
        if "sleep" in question:
            self.release.clear()
            self.release.wait(self.delay or 5)
        if "sensitive" in question:
            result = validate(SENSITIVE_QUESTION_SQL)
            out.update(
                status="awaiting_approval",
                attempts=[{"sql": SENSITIVE_QUESTION_SQL, "rewritten_sql": result.sql, "validation_errors": [], "execution_error": None}],
                retry_count=1,
                validation_result=dataclasses.asdict(result),
                trail=_trail(approval="waiting", executed="pending"),
            )
            return out
        if "blocked" in question:
            out.update(
                status="blocked",
                attempts=[{"sql": "DELETE FROM customers", "rewritten_sql": None, "validation_errors": ["Only SELECT statements are allowed."], "execution_error": None}],
                retry_count=1,
                error={"title": "Blocked by validation", "message": "Only read-only queries can run."},
                trail=_trail(approval="skipped", executed="skipped"),
            )
            return out

        out.update(
            status="success",
            attempts=[{"sql": "SELECT country, 1 AS n FROM customers", "rewritten_sql": "SELECT country, 1 AS n FROM customers LIMIT 1000", "validation_errors": [], "execution_error": None}],
            retry_count=1,
            rows=ROWS,
            columns=COLUMNS,
            execution_ms=12,
            finding="Two countries.",
            chart_spec={"kind": "bar", "x": "country", "y": "n"},
            trail=_trail(approval="skipped"),
        )
        return out
