"""backend/app/services/query_service.py: the wiring between the backend and ai/."""

from __future__ import annotations

import time

import pytest
from pydantic import SecretStr

from app.core.config import settings
from app.services import query_service
from app.services.query_service import _CancelCheck
from tests.agent.conftest import FakeEngine


@pytest.fixture
def service(monkeypatch: pytest.MonkeyPatch, mock_llm):
    """The service with a fake model and a fake engine, and a fresh agent for every test."""
    monkeypatch.setattr(query_service, "_agent", None)
    monkeypatch.setattr(settings, "google_api_key", SecretStr("fake-key-for-tests"))
    monkeypatch.setattr(query_service, "build_llm", lambda key: mock_llm)
    engine = FakeEngine(names=["country", "customers"], rows=[("France", 150), ("Germany", 180)])
    monkeypatch.setattr(query_service, "get_analytics_reader_engine", lambda: engine)
    mock_llm.sql_replies = ["```sql\nSELECT country, COUNT(*) AS customers FROM customers GROUP BY country\n```"]
    service = query_service
    service.engine = engine
    yield service
    monkeypatch.setattr(query_service, "_agent", None)


def test_run_agent_returns_a_valid_final_state(service) -> None:
    state = service.run_agent("How many customers are in each country?", run_id="run-42", user_id=3, user_role="analyst")
    assert state["status"] == "success"
    assert (state["run_id"], state["user_id"], state["max_retries"]) == ("run-42", 3, 2)
    assert [r["country"] for r in state["rows"]] == ["France", "Germany"]
    assert state["chart_spec"]["kind"] == "bar" and state["finding"]
    assert set(state) >= {"question", "attempts", "retry_count", "validation_result", "rows", "columns", "trail", "status"}


def test_the_agent_is_built_once_and_uses_the_real_validator_and_limits(service) -> None:
    first = service.get_agent()
    assert service.get_agent() is first
    service.run_agent("Customers per country?", "r1", 1, "analyst")
    assert service.engine.statements[0] == "SET TRANSACTION READ ONLY"
    assert service.engine.statements[1] == "SET LOCAL statement_timeout = '10000ms'"  # from the settings
    assert service.engine.statements[-1].endswith("GROUP BY country LIMIT 1000")  # rewritten by the real validator


def test_a_sensitive_question_waits_for_approval_through_the_real_wiring(service, mock_llm) -> None:
    mock_llm.sql_replies = ["```sql\nSELECT email FROM customers\n```"]
    state = service.run_agent("List customer emails", "r2", 1, "analyst")
    assert state["status"] == "awaiting_approval" and service.engine.statements == []


@pytest.mark.parametrize("question", ["", "   \n", "x" * 2001])
def test_bad_questions_are_refused_before_anything_runs(service, question) -> None:
    with pytest.raises(ValueError):
        service.run_agent(question, "r3", 1, "analyst")
    assert service.engine.statements == []


def test_a_missing_api_key_fails_when_the_agent_is_built(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(query_service, "_agent", None)
    monkeypatch.setattr(settings, "google_api_key", SecretStr(""))
    with pytest.raises(RuntimeError, match="GOOGLE_API_KEY is not set."):
        query_service.get_agent()
    assert query_service._agent is None


# ---------------------------------------------------------------------------
# _CancelCheck — deadline and cancellation logic


def test_cancel_check_returns_false_when_nothing_is_cancelled(monkeypatch) -> None:
    """With no DB, deadline in the future, it should return False (not raise)."""
    # Patch out the DB call so the test does not need a real database.
    monkeypatch.setattr(
        query_service, "get_app_sessionmaker",
        lambda: (lambda: __import__("contextlib").nullcontext(type("FakeDB", (), {"scalar": lambda *a, **k: None})()))
    )
    cc = _CancelCheck("run-999", deadline=time.monotonic() + 100)
    assert cc() is False
    assert cc.deadline_exceeded is False


def test_cancel_check_fires_on_expired_deadline() -> None:
    """When the deadline is in the past, cancel_check must return True immediately (no DB call)."""
    cc = _CancelCheck("run-999", deadline=time.monotonic() - 1)
    assert cc() is True
    assert cc.deadline_exceeded is True


def test_cancel_check_no_deadline_does_not_set_exceeded(monkeypatch) -> None:
    monkeypatch.setattr(
        query_service, "get_app_sessionmaker",
        lambda: (lambda: __import__("contextlib").nullcontext(type("FakeDB", (), {"scalar": lambda *a, **k: None})()))
    )
    cc = _CancelCheck("run-999", deadline=None)
    cc()
    assert cc.deadline_exceeded is False

