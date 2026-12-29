"""The only module in backend/ that imports from ai/.

It wires the agent's injected dependencies to the real ones (the Gemini cascade, the SQL validator, the
read-only database engine, the schema metadata and policy values) and persists every run: the question,
each SQL attempt, the outcome, and an audit entry. The agent itself never opens a database connection
or reads a setting.

Runs and the 25 second wait
---------------------------
An agent run can take a while: up to three SQL attempts, each possibly several Gemini calls of up to 30
seconds. A web request must not wait that long (Render's proxy may cut it at about 30 seconds), so the
route starts the run on a worker thread and waits at most ASK_WAIT_SECONDS. If the run is not finished by
then the route answers 202 with the run as it is ('running') and the client polls GET /query/{run_id};
the worker keeps going and saves the outcome when it finishes.

Per-run deadline
----------------
An overall deadline (settings.query_run_deadline_seconds) is injected into the cancel_check so that
a run never consumes a worker thread indefinitely. When the deadline fires, the run is saved as
'failed' with a user-readable message.
"""

from __future__ import annotations

import logging
import sys
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session

# ai/ is a sibling of backend/, not inside it. Make it importable no matter where the process was started
# (uvicorn runs from backend/; pytest adds the repository root through pytest.ini).
REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ai.agent.graph import create_agent  # noqa: E402
from ai.agent.state import AgentState, initial_state  # noqa: E402
from ai.llm import build_llm  # noqa: E402
from ai.schema.context import SchemaInfo  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.database.base import AnalyticsBase  # noqa: E402
from app.database.connection import get_analytics_reader_engine, get_app_sessionmaker  # noqa: E402
from app.models import analytics as _analytics  # noqa: E402,F401  (registers the tables)
from app.models.app import QueryRun  # noqa: E402
from app.security import policy, validate  # noqa: E402
from app.services import audit_service  # noqa: E402
from app.services.approval_service import create_approval  # noqa: E402
from app.services.query_run_service import (  # noqa: E402
    TERMINAL_STATUSES,
    create_run,
    get_run_by_run_id,
    save_attempts,
    update_run_from_state,
)

logger = logging.getLogger(__name__)

MAX_QUESTION_LENGTH = 2000  # the same limit as the API's AskRequest
MAX_RETRIES = 2
ASK_WAIT_SECONDS = 25
MAX_WORKERS = 4

_agent = None
_lock = threading.Lock()
_executor = ThreadPoolExecutor(max_workers=MAX_WORKERS, thread_name_prefix="query-run")


def get_agent():
    """The compiled agent, built once and reused."""
    global _agent
    with _lock:
        if _agent is None:
            _agent = create_agent(
                llm=build_llm(settings.google_api_key.get_secret_value()),
                validator=validate,
                engine=get_analytics_reader_engine(),
                schema=SchemaInfo(
                    metadata=AnalyticsBase.metadata,
                    allowed_tables=policy.ALLOWED_TABLES,
                    sensitive_columns=policy.SENSITIVE_COLUMNS,
                    row_estimates=policy.TABLE_ROW_ESTIMATES,
                    max_rows=policy.MAX_ROWS,
                ),
                max_rows=policy.MAX_ROWS,
                statement_timeout=f"{settings.analytics_statement_timeout_ms}ms",
            )
        return _agent


class _CancelCheck:
    """Callable injected into the agent state.  Returns True when the run should stop.

    Two conditions cause it to fire:
    - The user cancelled the run (status == 'cancelled' in the DB).
    - The overall run deadline has elapsed.

    ``deadline_exceeded`` is set to True in the second case so the caller can distinguish
    a deadline-triggered stop from an explicit user cancellation.
    """

    def __init__(self, run_id: str, deadline: float | None = None) -> None:
        self._run_id = run_id
        self._deadline = deadline
        self.deadline_exceeded = False

    def __call__(self) -> bool:
        if self._deadline is not None and time.monotonic() > self._deadline:
            self.deadline_exceeded = True
            return True
        with get_app_sessionmaker()() as check_db:
            r = get_run_by_run_id(check_db, self._run_id)
            return r is not None and r.status == "cancelled"


def run_agent(question: str, run_id: str, user_id: int, user_role: str, cancel_check: Any = None) -> AgentState:
    """Run the agent synchronously and return the final state (nothing is saved)."""
    question = question.strip()
    if not question:
        raise ValueError("The question is empty.")
    if len(question) > MAX_QUESTION_LENGTH:
        raise ValueError(f"The question is too long (at most {MAX_QUESTION_LENGTH} characters).")
    state = initial_state(question, run_id, user_id, user_role, MAX_RETRIES)
    if cancel_check is not None:
        state["cancel_check"] = cancel_check
    return get_agent().invoke(state)


def failed_state(question: str, run_id: str, user_id: int, user_role: str, title: str, message: str) -> AgentState:
    state = initial_state(question, run_id, user_id, user_role, MAX_RETRIES)
    state["status"] = "failed"
    state["error"] = {"title": title, "message": message}
    return state


def finish_run(db: Session, run: QueryRun, state: AgentState) -> QueryRun:
    """Save the outcome of a run: the run row, its attempts and, once it is finished, an audit entry.
    Commits. A run that is waiting for approval is parked here too."""
    # Re-read from the database: the user may have cancelled while the agent was running.
    # If so, discard the agent result — the cancellation wins.
    db.refresh(run)
    if run.status == "cancelled":
        return run
    update_run_from_state(db, run, state)
    save_attempts(db, run, state.get("attempts", []))
    if state["status"] == "awaiting_approval":
        create_approval(db, run, state)
    elif state["status"] in TERMINAL_STATUSES:
        attempts = state.get("attempts") or []
        rows = state.get("rows")
        audit_service.write(
            db,
            run.user,
            audit_service.QUERY_COMPLETED,
            meta={
                "question": run.question,
                "status": state["status"],
                "sql": attempts[-1]["rewritten_sql"] if attempts else None,
                "row_count": len(rows) if rows else None,  # the number only, never the rows
                "duration_ms": state.get("execution_ms"),
                "run_id": run.run_id,
            },
        )
        # Reviewer-bypass audit: a reviewer's own query skips the approval gate by design.
        # Every such bypass is recorded so it can be reviewed independently.
        if state.get("reviewer_bypassed_approval"):
            sensitive = (state.get("validation_result") or {}).get("sensitive_columns") or []
            audit_service.write(
                db,
                run.user,
                audit_service.QUERY_REVIEWER_BYPASS,
                meta={
                    "run_id": run.run_id,
                    "question": run.question,
                    "sensitive_columns": sensitive,
                },
            )
    db.commit()
    return run


def start_run(db: Session, question: str, user_id: int) -> QueryRun:
    """Create the run row (status 'running') and commit it, so it can be polled straight away."""
    run = create_run(db, str(uuid4()), user_id, question)
    db.commit()
    return run


def execute_run(db: Session, run: QueryRun, question: str, user_id: int, user_role: str) -> AgentState:
    """Run the agent for an existing run and save the outcome."""
    deadline = (
        time.monotonic() + settings.query_run_deadline_seconds
        if settings.query_run_deadline_seconds > 0
        else None
    )
    cancel_check = _CancelCheck(run.run_id, deadline=deadline)
    try:
        state = run_agent(question, run.run_id, user_id, user_role, cancel_check=cancel_check)
    except Exception as error:  # a crash is a failed run; the error text is never passed on
        logger.warning("Agent run %s crashed (%s).", run.run_id, type(error).__name__)
        state = failed_state(question, run.run_id, user_id, user_role, "Unexpected error", "Something went wrong while answering. Try again.")
    # A run that ended with status 'running' was cut short by cancellation or the deadline.
    if state["status"] == "running":
        if cancel_check.deadline_exceeded:
            state = failed_state(
                question, run.run_id, user_id, user_role,
                "Query timed out",
                f"The query took longer than {settings.query_run_deadline_seconds} seconds and was stopped. Try a shorter or simpler question.",
            )
        else:
            state = failed_state(question, run.run_id, user_id, user_role, "Query cancelled", "The query was cancelled.")
    finish_run(db, run, state)
    return state


def run_query(db: Session, question: str, user_id: int, user_role: str) -> tuple[QueryRun, AgentState]:
    """Ask a question and wait for the answer. Returns the saved run and the final agent state."""
    run = start_run(db, question, user_id)
    state = execute_run(db, run, question, user_id, user_role)
    return run, state


def _background(run_id: str, question: str, user_id: int, user_role: str) -> None:
    """Run and save a query on a worker thread, with a session of its own."""
    with get_app_sessionmaker()() as db:
        try:
            run = get_run_by_run_id(db, run_id)
            execute_run(db, run, question, user_id, user_role)
        except Exception as error:
            logger.warning("Saving run %s failed (%s).", run_id, type(error).__name__)
            db.rollback()
            run = get_run_by_run_id(db, run_id)
            if run is not None and run.status == "running":
                finish_run(db, run, failed_state(question, run_id, user_id, user_role, "Unexpected error", "The answer could not be saved."))


def submit_run(run_id: str, question: str, user_id: int, user_role: str) -> Future:
    """Start a run on a worker thread. The caller waits on the future for as long as it can afford to."""
    return _executor.submit(_background, run_id, question, user_id, user_role)

