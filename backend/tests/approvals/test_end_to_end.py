"""The whole approval path with the real graph, the real validator and the real read-only database.

Only the language model is replaced (by the mock from tests/agent). Needs the Compose database,
provisioned, migrated and loaded (docs/database.md); skipped if it is not reachable.
"""

from __future__ import annotations

import pytest
from pydantic import SecretStr
from sqlalchemy import select

from app.core.config import settings as app_settings
from app.models.app import AuditLog, QueryRun
from app.services import query_service
from tests.agent.conftest import mock_llm  # noqa: F401  (fixture)
from tests.db.conftest import analytics_ready, settings  # noqa: F401  (fixtures)

QUESTION = "List every customer's email address"


@pytest.fixture
def real_agent(monkeypatch, mock_llm, analytics_ready, session_factory, db):  # noqa: F811
    monkeypatch.setattr(query_service, "_agent", None)
    monkeypatch.setattr(app_settings, "google_api_key", SecretStr("fake-key-for-tests"))
    monkeypatch.setattr(query_service, "build_llm", lambda key: mock_llm)
    monkeypatch.setattr(query_service, "get_app_sessionmaker", lambda: session_factory)
    mock_llm.sql_replies = ["```sql\nSELECT id, email FROM customers ORDER BY id\n```"]
    yield mock_llm
    monkeypatch.setattr(query_service, "_agent", None)


def test_a_sensitive_query_waits_then_runs_for_real_once_approved(real_agent, signed_in, db) -> None:
    analyst, reviewer = signed_in("analyst"), signed_in("reviewer")

    asked = analyst.post("/query/ask", json={"question": QUESTION})
    assert asked.status_code == 200
    body = asked.json()
    assert body["status"] == "awaiting_approval" and body["rows"] is None
    assert body["approval"]["status"] == "pending" and "customers.email" in body["approval"]["reason"]
    run_id = body["id"]
    assert db.scalars(select(QueryRun)).one().saved_state is not None
    assert real_agent.sql_calls == 1

    queue = reviewer.get("/approvals").json()["items"]
    assert [i["run_id"] for i in queue] == [run_id] and queue[0]["sql"].endswith("LIMIT 1000")

    approved = reviewer.post(f"/approvals/{run_id}/approve")
    assert approved.status_code == 200, approved.text
    result = approved.json()
    assert result["status"] == "success" and result["approval"]["status"] == "approved"
    assert len(result["rows"]) == 1000 and result["rows"][0]["email"].endswith("@example.com")
    assert real_agent.sql_calls == 1  # resuming did not ask the model again

    db.expire_all()
    run = db.scalars(select(QueryRun)).one()
    assert run.saved_state is None and len(run.rows) == 1000
    completed = db.scalars(select(AuditLog).where(AuditLog.action == "query.completed")).one()
    assert completed.user_id == analyst.user.id and completed.meta["row_count"] == 1000
    assert "@example.com" not in str(completed.meta)  # the number of rows, never the rows
    assert [i["run_id"] for i in reviewer.get("/approvals").json()["items"]] == []


def test_a_rejected_sensitive_query_never_touches_the_database(real_agent, signed_in, db) -> None:
    analyst, reviewer = signed_in("analyst"), signed_in("reviewer")
    run_id = analyst.post("/query/ask", json={"question": QUESTION}).json()["id"]
    rejected = reviewer.post(f"/approvals/{run_id}/reject", json={"reason": "Emails are not needed here."})
    assert rejected.status_code == 200 and rejected.json()["status"] == "rejected"
    run = db.scalars(select(QueryRun)).one()
    assert run.rows is None and run.saved_state is None
