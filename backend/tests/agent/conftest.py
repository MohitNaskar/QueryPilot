"""Fixtures for the agent tests. Nothing here needs a database or a Gemini key."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import date
from unittest.mock import MagicMock

import pytest
import sqlalchemy as sa
from langchain_core.messages import AIMessage

from ai.agent.state import AgentState, initial_state
from ai.schema.context import SchemaInfo
from app.database.base import AnalyticsBase
from app.models import analytics as _analytics  # noqa: F401  (registers the tables)
from app.security import ValidationResult, policy
from tests.db.conftest import analytics_ready, settings  # noqa: F401  (database fixtures shared with tests/db)

FINDING_MARKER = "Write exactly one sentence"
DEFAULT_SQL_REPLY = "```sql\nSELECT 1\n```"
DEFAULT_FINDING = "Office Supplies grew fastest, up 57.6% to $11,667."


def valid_result(sql: str = "SELECT 1", **overrides) -> ValidationResult:
    values = dict(valid=True, sql=sql, errors=[], warnings=[], sensitive_columns=[], needs_approval=False, cost_estimate=None)
    values.update(overrides)
    return ValidationResult(**values)


def invalid_result(*errors: str) -> ValidationResult:
    return ValidationResult(valid=False, sql=None, errors=list(errors) or ["Only SELECT statements are allowed. Got: Delete."])


@pytest.fixture
def mock_llm() -> MagicMock:
    """A model that answers SQL requests with `sql_replies` (the last one repeats) and the one-sentence
    summary request with `finding`. Set `llm.error` to make every call fail."""
    llm = MagicMock()
    llm.sql_replies = [DEFAULT_SQL_REPLY]
    llm.finding = DEFAULT_FINDING
    llm.error = None
    llm.sql_calls = 0

    def invoke(messages):
        if llm.error is not None:
            raise llm.error
        if FINDING_MARKER in messages[-1].content:
            if isinstance(llm.finding, Exception):
                raise llm.finding
            return AIMessage(content=llm.finding)
        reply = llm.sql_replies[min(llm.sql_calls, len(llm.sql_replies) - 1)]
        llm.sql_calls += 1
        return AIMessage(content=reply)

    llm.invoke.side_effect = invoke
    return llm


@pytest.fixture
def mock_validator() -> MagicMock:
    """Approves everything and returns the SQL unchanged. Set `.side_effect` or `.return_value` to change."""
    validator = MagicMock()
    validator.side_effect = lambda sql: valid_result(sql)
    return validator


class FakeResult:
    def __init__(self, names, rows):
        self._names, self._rows = names, rows

    def keys(self):
        return self._names

    def fetchmany(self, size):
        return self._rows[:size]


class FakeConnection:
    def __init__(self, engine: "FakeEngine"):
        self.engine = engine
        self.statements: list[str] = []

    def begin(self):
        @contextmanager
        def transaction():
            yield self

        return transaction()

    def execute(self, statement):
        text = getattr(statement, "text", str(statement)).replace("\\:", ":")
        self.statements.append(text)
        self.engine.statements.append(text)
        if text.startswith("SET "):
            return None
        scripted = self.engine.error_script
        if scripted:
            error = scripted.pop(0)
            if error is not None:
                raise error
        elif self.engine.error is not None:
            raise self.engine.error
        return FakeResult(self.engine.names, self.engine.rows)


class FakeEngine:
    """Records every statement. `rows` / `names` are the query result. `error` is raised by every query;
    `error_script` is consumed one entry per query instead (None means that query succeeds)."""

    def __init__(self, names=("n",), rows=((1,),), error: Exception | None = None, error_script: list | None = None):
        self.names, self.rows, self.error = list(names), list(rows), error
        self.error_script = list(error_script or [])
        self.statements: list[str] = []

    @contextmanager
    def connect(self):
        yield FakeConnection(self)


@pytest.fixture
def mock_engine() -> FakeEngine:
    return FakeEngine()


def timeout_error() -> sa.exc.OperationalError:
    return sa.exc.OperationalError("SELECT 1", {}, Exception("canceling statement due to statement timeout"))


def db_error(message: str = 'column "foo" does not exist') -> sa.exc.ProgrammingError:
    return sa.exc.ProgrammingError("SELECT foo", {}, Exception(message))


@pytest.fixture
def schema_info() -> SchemaInfo:
    return SchemaInfo(
        metadata=AnalyticsBase.metadata,
        allowed_tables=policy.ALLOWED_TABLES,
        sensitive_columns=policy.SENSITIVE_COLUMNS,
        row_estimates=policy.TABLE_ROW_ESTIMATES,
        max_rows=policy.MAX_ROWS,
    )


@pytest.fixture
def make_state():
    """A fresh agent state, with any key overridden."""

    def make(question: str = "How many customers are there?", **overrides) -> AgentState:
        state = initial_state(question, run_id="run-1", user_id=7, user_role="analyst")
        state["schema_context"] = "SCHEMA"
        state.update(overrides)
        return state

    return make


TODAY = date(2026, 12, 17)
