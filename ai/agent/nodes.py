"""The agent's nodes. Each takes the state and returns only the keys that change.

Dependencies (the model, the validator, the engine, the schema) are injected through the make_* factories;
nothing here imports from backend/.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import re
import time
from collections.abc import Callable
from datetime import date, datetime, time as dtime
from decimal import Decimal
from typing import Any

import sqlalchemy as sa
from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy.exc import SQLAlchemyError

from ai.agent.prompts import (
    build_finding_prompt,
    build_first_attempt_message,
    build_retry_message,
    build_system_prompt,
)
from ai.agent.state import AgentState, SqlAttempt, TrailStepDict
from ai.schema.context import SchemaInfo, build_schema_context

logger = logging.getLogger(__name__)

Node = Callable[[AgentState], dict]

STEP_ORDER = ["generated", "validated", "approved", "executed"]
TITLE_LIMIT = 60
FINDING_LIMIT = 400
MAX_BAR_CATEGORIES = 30  # more categories than this are unreadable as bars: show the table instead

# Validation errors that mean "the SQL was not usable text" rather than "a policy rule said no".
UNUSABLE_SQL_ERRORS = (
    "SQL could not be parsed.",
    "SQL could not be analysed.",
    "The query could not be safely normalised.",
    "No SQL found in response.",
)

DATE_LIKE = re.compile(
    r"^(\d{4}(-Q[1-4]|-\d{2}(-\d{2}([ T].*)?)?)?|(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? \d{4})$",
    re.I,
)
# Numeric columns that hold a ratio or a percentage rather than money.
RATIO_NAME = re.compile(r"(rate|ratio|share|growth|margin|retention|pct|percent)", re.I)
ALREADY_PERCENT_NAME = re.compile(r"(pct|percent)", re.I)


# ---------------------------------------------------------------------------
# Trail helpers
# ---------------------------------------------------------------------------


def detail(text: str, outcome: str = "info") -> dict:
    return {"text": text, "outcome": outcome}


def put_step(
    trail: list[TrailStepDict],
    step_id: str,
    *,
    state: str,
    summary: str,
    details: list[dict] | None = None,
    extra: list[dict] | None = None,
) -> list[TrailStepDict]:
    """Return a copy of the trail with one step created or updated. `details` replaces the step's
    details, `extra` appends to them."""
    steps: list[TrailStepDict] = [{**s, "details": list(s["details"])} for s in trail]
    step = next((s for s in steps if s["id"] == step_id), None)
    if step is None:
        step = {"id": step_id, "state": state, "summary": summary, "details": []}
        steps.append(step)
    step["state"], step["summary"] = state, summary
    if details is not None:
        step["details"] = list(details)
    step["details"].extend(extra or [])
    steps.sort(key=lambda s: STEP_ORDER.index(s["id"]))
    return steps


# ---------------------------------------------------------------------------
# Small pure helpers
# ---------------------------------------------------------------------------


def response_text(response: Any) -> str:
    """The text of a model reply. Newer Gemini models return a list of content parts, not a string."""
    content = getattr(response, "content", response)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict) and isinstance(part.get("text"), str):
                parts.append(part["text"])
        return "".join(parts)
    return ""


def extract_sql(text: str) -> str | None:
    """The SQL in a model reply: a ```sql block, else the first SELECT (or WITH ... AS (), else None."""
    fenced = re.search(r"```sql[ \t]*\r?\n?(.*?)(?:```|$)", text, re.I | re.S)
    if fenced:
        return fenced.group(1).strip() or None
    # The query starts at whichever comes first: SELECT, or a WITH <name> AS ( that opens a CTE.
    starts = [
        m.start()
        for m in (re.search(r"\bSELECT\b", text, re.I), re.search(r"\bWITH\s+(?:RECURSIVE\s+)?\w+\s+AS\s*\(", text, re.I))
        if m
    ]
    if starts:
        return text[min(starts) :].split("```")[0].strip() or None
    return None


def serialise_result(result: Any) -> dict:
    """A ValidationResult (a dataclass) or a mapping, as a plain dict."""
    if dataclasses.is_dataclass(result) and not isinstance(result, type):
        return dataclasses.asdict(result)
    return dict(result)


def classify_failure(errors: list[str]) -> str:
    """'blocked' when a policy rule refused the SQL, 'failed' when it was simply unusable text."""
    return "blocked" if any(e not in UNUSABLE_SQL_ERRORS for e in errors) else "failed"


def humanise(name: str) -> str:
    text = re.sub(r"[_\s]+", " ", name).strip()
    return text[:1].upper() + text[1:]


def to_cell(value: Any) -> Any:
    """A database value as a JSON-friendly cell: str, int, float or None."""
    if value is None or isinstance(value, (str, int)) and not isinstance(value, bool):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, float):
        return value if value == value and value not in (float("inf"), float("-inf")) else None  # NaN/inf are not JSON
    if isinstance(value, (datetime, date, dtime)):
        return value.isoformat(sep=" ") if isinstance(value, datetime) else value.isoformat()
    return str(value)


def unique_keys(names: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    keys = []
    for name in names:
        seen[name] = seen.get(name, 0) + 1
        keys.append(name if seen[name] == 1 else f"{name}_{seen[name]}")
    return keys


def build_columns_and_rows(names: list[str], raw_rows: list[tuple]) -> tuple[list[dict], list[dict]]:
    """Result columns ({key, label, kind}) and rows (list of dicts) from a database result.

    kind is "integer" for whole numbers, "currency" for decimals, "text" for anything else. A decimal
    column named like a ratio (rate, growth, share, margin, ...) is "percent" instead, and a fraction
    (0.57) is scaled to percent units (57.0) because that is what the frontend shows.
    """
    keys = unique_keys(names)
    cells = [[to_cell(value) for value in row] for row in raw_rows]
    columns, scale = [], []
    for index, (key, name) in enumerate(zip(keys, names)):
        values = [row[index] for row in cells if row[index] is not None]
        sample = values[0] if values else None
        kind, factor = "text", 1
        if isinstance(sample, int):
            kind = "integer"
        elif isinstance(sample, float):
            kind = "currency"
            if RATIO_NAME.search(name):
                kind = "percent"
                if not ALREADY_PERCENT_NAME.search(name) and all(abs(v) <= 10 for v in values):
                    factor = 100
        columns.append({"key": key, "label": humanise(name), "kind": kind})
        scale.append(factor)
    rows = [
        {key: (round(cell * f, 4) if f != 1 and cell is not None else cell) for key, cell, f in zip(keys, row, scale)}
        for row in cells
    ]
    return columns, rows


def short_title(question: str) -> str:
    text = " ".join(question.split()).rstrip("?.! ")
    if len(text) <= TITLE_LIMIT:
        return text
    cut = text[: TITLE_LIMIT - 1].rsplit(" ", 1)[0].rstrip(",;: ")
    return cut + "…"


def literal_text(sql: str) -> sa.TextClause:
    """SQL text with every ':' escaped, so SQLAlchemy never mistakes part of a query for a bind
    parameter. Percent signs are escaped by SQLAlchemy itself."""
    return sa.text(sql.replace(":", r"\:"))


def _numeric_kinds(columns: list[dict]) -> list[dict]:
    return [c for c in columns if c["kind"] in ("currency", "integer", "percent")]


def choose_chart(question: str, columns: list[dict], rows: list[dict]) -> tuple[dict | None, str | None]:
    """The chart for a result, decided from its shape (no model call). Returns (chart, reason_if_none)."""
    title = short_title(question)
    numeric = _numeric_kinds(columns)
    text_cols = [c for c in columns if c["kind"] == "text"]

    # Rule 1: a single value shown large.
    if len(rows) == 1 and len(numeric) == 1:
        value = numeric[0]
        spec = {"kind": "number", "title": title, "valueKey": value["key"], "valueLabel": value["label"], "unit": _unit(value)}
        if text_cols:
            spec["caption"] = str(rows[0].get(text_cols[0]["key"]) or "")
        return spec, None

    # Rules 2 & 3: use the first text column as category and the last numeric column as value.
    # Using the last numeric column picks the most derived metric (e.g. growth rather than revenue).
    if len(rows) >= 2 and text_cols and numeric:
        cat = text_cols[0]
        value = numeric[-1]
        labels = [str(r[cat["key"]]) for r in rows if r[cat["key"]] is not None]
        # Rule 2: a trend over time.
        if labels and all(DATE_LIKE.match(label) for label in labels):
            return (
                {
                    "kind": "line", "title": title, "xKey": cat["key"], "xLabel": cat["label"],
                    "yKey": value["key"], "yLabel": value["label"], "unit": _unit(value),
                },
                None,
            )  # fmt: skip
        # Rule 3: categories compared.
        if len(rows) <= MAX_BAR_CATEGORIES:
            return (
                {
                    "kind": "bar", "title": title, "categoryKey": cat["key"], "categoryLabel": cat["label"],
                    "valueKey": value["key"], "valueLabel": value["label"], "unit": _unit(value),
                },
                None,
            )  # fmt: skip

    # Rule 4: the table says it best.
    return None, "Results are best shown as a table."


def _unit(column: dict) -> str:
    return {"currency": "currency", "percent": "percent"}.get(column["kind"], "integer")


def is_timeout(error: Exception) -> bool:
    original = getattr(error, "orig", error)
    return type(original).__name__ == "QueryCanceled" or "statement timeout" in str(original).lower()


def short_error(error: Exception) -> str:
    """A database error as one short line, without the SQL text."""
    message = str(getattr(error, "orig", error)).strip().splitlines()
    return (message[0] if message else type(error).__name__)[:300]


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------


def make_build_schema_context_node(schema: SchemaInfo, today: Callable[[], date] = date.today) -> Node:
    def build_schema_context_node(state: AgentState) -> dict:
        if state["schema_context"] is not None:
            return {}
        return {"schema_context": build_schema_context(schema, today())}

    return build_schema_context_node


def make_generate_sql_node(llm: Any) -> Node:
    def generate_sql_node(state: AgentState) -> dict:
        if state.get("skip_to_execution"):
            return {}  # resuming after approval: keep the attempts we have, do not call the model
        attempts = list(state["attempts"])
        count = state["retry_count"]
        if count == 0:
            user_message = build_first_attempt_message(state["question"])
        else:
            user_message = build_retry_message(state["question"], attempts[-1], count)
        messages = [SystemMessage(build_system_prompt(state["schema_context"] or "")), HumanMessage(user_message)]

        try:
            response = llm.invoke(messages)
        except Exception as error:  # every model in the cascade failed; never echo the error text
            logger.warning("SQL generation failed (%s).", type(error).__name__)
            trail = put_step(
                state["trail"], "generated", state="failed", summary="The language model could not be reached",
                extra=[detail("No model in the cascade answered.", "fail")],
            )  # fmt: skip
            return {
                "status": "failed",
                "error": {
                    "title": "The language model is unavailable",
                    "message": "No model could write the query right now. Try again in a moment.",
                },
                "trail": trail,
            }

        sql = extract_sql(response_text(response))
        number = count + 1
        if sql is None:
            attempts.append(
                {"sql": "", "rewritten_sql": None, "validation_errors": ["No SQL found in response."], "execution_error": None}
            )
            note = detail(f"Attempt {number}: the model did not return any SQL.", "fail")
        else:
            attempts.append({"sql": sql, "rewritten_sql": None, "validation_errors": [], "execution_error": None})
            note = detail(f"Attempt {number}: SQL written.", "pass")
        trail = put_step(
            state["trail"], "generated", state="done", summary=f"SQL written (attempt {number})", extra=[note]
        )
        return {"attempts": attempts, "retry_count": number, "trail": trail}

    return generate_sql_node


def make_validate_sql_node(validator: Callable[[str], Any]) -> Node:
    def validate_sql_node(state: AgentState) -> dict:
        if state.get("skip_to_execution"):
            return {}  # resuming after approval: keep the validation_result that was approved
        attempts = [dict(a) for a in state["attempts"]]
        last = attempts[-1]
        if not last["sql"].strip():
            # Nothing to validate: keep the reason the generate node recorded.
            errors = last["validation_errors"] or ["No SQL found in response."]
            result = {"valid": False, "sql": None, "errors": errors, "warnings": [], "sensitive_columns": [],
                      "needs_approval": False, "cost_estimate": None}  # fmt: skip
        else:
            result = serialise_result(validator(last["sql"]))
        last["rewritten_sql"] = result["sql"] if result["valid"] else None
        last["validation_errors"] = list(result["errors"])

        number = len(attempts)
        if result["valid"]:
            notes = [detail("A single read-only SELECT on the allowed tables.", "pass")]
            notes += [detail(w, "warn" if "sensitive" in w or "large" in w or "joins" in w else "info") for w in result["warnings"]]
            estimate = result.get("cost_estimate")
            if estimate:
                notes.append(detail(f"Estimated rows scanned: {estimate['rows_scanned']:,}.", "info"))
            trail = put_step(state["trail"], "validated", state="done", summary="Checked and approved to run", extra=notes)
        else:
            notes = [detail(f"Attempt {number} rejected: {error}", "fail") for error in result["errors"]]
            trail = put_step(state["trail"], "validated", state="running", summary="Checking the query", extra=notes)
        return {"validation_result": result, "attempts": attempts, "trail": trail}

    return validate_sql_node


def make_execute_sql_node(engine: Any, *, max_rows: int = 1000, statement_timeout: str = "10s") -> Node:
    if not re.fullmatch(r"\d+(ms|s|min)", statement_timeout):
        raise ValueError("statement_timeout must look like '10s', '500ms' or '1min'.")

    def execute_sql_node(state: AgentState) -> dict:
        attempts = [dict(a) for a in state["attempts"]]
        last = attempts[-1]
        result = state["validation_result"] or {}

        # Only SQL the validator approved may run, and only its rewritten form.
        if not result.get("valid") or not result.get("sql"):
            last["execution_error"] = "The query was not approved for execution."
            trail = put_step(state["trail"], "executed", state="failed", summary="Not run", extra=[detail(last["execution_error"], "fail")])
            return {"attempts": attempts, "trail": trail}

        started = time.perf_counter()
        try:
            with engine.connect() as connection:
                with connection.begin():
                    # Set on this transaction every time, never relying on role defaults.  They
                    # end with the transaction, so a pooled connection never carries them forward.
                    connection.execute(sa.text("SET TRANSACTION READ ONLY"))
                    connection.execute(sa.text(f"SET LOCAL statement_timeout = '{statement_timeout}'"))
                    connection.execute(sa.text("SET LOCAL TIME ZONE 'UTC'"))
                    cursor = connection.execute(literal_text(result["sql"]))
                    names = list(cursor.keys())
                    raw_rows = [tuple(row) for row in cursor.fetchmany(max_rows)]
        except SQLAlchemyError as error:
            elapsed = int((time.perf_counter() - started) * 1000)
            if is_timeout(error):
                trail = put_step(
                    state["trail"], "executed", state="failed", summary="Timed out",
                    extra=[detail(f"Stopped after {statement_timeout} (statement timeout).", "fail")],
                )  # fmt: skip
                return {
                    "status": "timed_out",
                    "error": {
                        "title": "The query timed out",
                        "message": f"It ran for longer than {statement_timeout} and was stopped. Try a narrower question.",
                    },
                    "execution_ms": elapsed,
                    "trail": trail,
                }
            last["execution_error"] = short_error(error)
            trail = put_step(
                state["trail"], "executed", state="running", summary="Running the query",
                extra=[detail(f"Attempt {len(attempts)} failed: {last['execution_error']}", "fail")],
            )  # fmt: skip
            return {"attempts": attempts, "trail": trail}
        except Exception as error:  # an unexpected failure is a failed run, not a crash
            logger.warning("Query execution failed unexpectedly (%s).", type(error).__name__)
            last["execution_error"] = "Unexpected error while running the query."
            trail = put_step(state["trail"], "executed", state="failed", summary="Failed", extra=[detail(last["execution_error"], "fail")])
            return {"attempts": attempts, "trail": trail}

        elapsed = int((time.perf_counter() - started) * 1000)
        columns, rows = build_columns_and_rows(names, raw_rows)
        trail = put_step(
            state["trail"], "executed", state="done", summary=f"{len(rows):,} row{'s' if len(rows) != 1 else ''} in {elapsed} ms",
            extra=[detail("Ran read-only with a 10 second limit.", "pass")],
        )  # fmt: skip
        return {"rows": rows, "columns": columns, "execution_ms": elapsed, "trail": trail}

    return execute_sql_node


def make_format_result_node(llm: Any, *, finding_sample_rows: int = 5) -> Node:
    def format_result_node(state: AgentState) -> dict:
        rows, columns = state["rows"] or [], state["columns"] or []
        if not rows:
            return {
                "status": "no_rows",
                "finding": "The query returned no rows.",
                "trail": put_step(state["trail"], "executed", state="done", summary="No rows returned"),
            }

        finding = None
        sample = json.dumps(rows[:finding_sample_rows], default=str) if finding_sample_rows > 0 else ""
        prompt = build_finding_prompt(state["question"], len(rows), [c["key"] for c in columns], sample)
        try:
            text = response_text(llm.invoke([HumanMessage(prompt)])).strip()
            finding = " ".join(text.split())[:FINDING_LIMIT] or None
        except Exception as error:
            logger.warning("Writing the finding failed (%s).", type(error).__name__)

        chart, reason = choose_chart(state["question"], columns, rows)
        status = "retried" if state["retry_count"] > 1 else "success"
        return {"status": status, "finding": finding, "chart_spec": chart, "no_chart_reason": reason, "trail": state["trail"]}

    return format_result_node


# --- terminal nodes ----------------------------------------------------------------------------


def reviewer_bypass_node(state: AgentState) -> dict:
    """Record that a reviewer's own query is running without a separate approval step.

    Reviewers' own queries bypass the approval gate by design — a reviewer is trusted to
    assess their own SQL — but every bypass is flagged in the trail and in a dedicated
    audit log entry (written by the backend service layer, not here).
    """
    result = state["validation_result"] or {}
    sensitive = result.get("sensitive_columns", [])
    reasons = [detail("Reviewer's own queries run without a separate approval step.", "info")]
    if sensitive:
        reasons.append(detail("Sensitive columns accessed: " + ", ".join(sensitive) + ".", "warn"))
    trail = put_step(
        state["trail"], "approved", state="done",
        summary="Reviewer query — approval gate bypassed",
        details=reasons,
    )
    return {"reviewer_bypassed_approval": True, "trail": trail}


def awaiting_approval_node(state: AgentState) -> dict:
    result = state["validation_result"] or {}
    reasons = []
    if result.get("sensitive_columns"):
        reasons.append(detail("Reads sensitive columns: " + ", ".join(result["sensitive_columns"]) + ".", "warn"))
    for warning in result.get("warnings", []):
        if "large" in warning or "joins" in warning:
            reasons.append(detail(warning, "warn"))
    trail = put_step(
        state["trail"], "approved", state="waiting", summary="Waiting for a reviewer to approve",
        details=reasons or [detail("A reviewer must approve this query.", "warn")],
    )  # fmt: skip
    trail = put_step(trail, "executed", state="pending", summary="Runs after approval")
    return {"status": "awaiting_approval", "trail": trail}


def blocked_node(state: AgentState) -> dict:
    errors = (state["validation_result"] or {}).get("errors") or ["The query was refused."]
    trail = put_step(state["trail"], "validated", state="blocked", summary="Blocked by the safety checks")
    trail = put_step(trail, "executed", state="skipped", summary="Not run")
    return {
        "status": "blocked",
        "error": {"title": "Blocked by validation", "message": f"{errors[0]} The query was not run."},
        "trail": trail,
    }


def failed_node(state: AgentState) -> dict:
    last = state["attempts"][-1] if state["attempts"] else None
    if last is not None and last["execution_error"]:
        trail = put_step(state["trail"], "executed", state="failed", summary="Failed")
        message = "The query could not be run: " + last["execution_error"]
    else:
        trail = put_step(state["trail"], "validated", state="failed", summary="No usable query")
        trail = put_step(trail, "executed", state="skipped", summary="Not run")
        message = "No valid query could be written for this question."
    attempts = len(state["attempts"])
    message += f" ({attempts} attempt{'s' if attempts != 1 else ''}.)"
    return {"status": "failed", "error": {"title": "Could not answer this question", "message": message}, "trail": trail}
