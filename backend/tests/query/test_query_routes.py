"""POST /query/ask, GET /query/history and GET /query/{run_id}, with a fake agent and real PostgreSQL."""

from __future__ import annotations

import time

import pytest
from sqlalchemy import select

from app.api.rate_limit import limiter
from app.models.app import AuditLog, QueryApproval, QueryAttempt, QueryRun
from app.services import query_run_service, query_service

QUESTION = "How many customers are in each country?"


def ask(client, question=QUESTION):
    return client.post("/query/ask", json={"question": question})


def poll(client, run_id, until="running", timeout=5.0):
    """Poll GET /query/{run_id} until the status is no longer `until`."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        body = client.get(f"/query/{run_id}").json()
        if body["status"] != until:
            return body
        time.sleep(0.05)
    raise AssertionError("the run did not finish")


# --------------------------------------------------------------------------- /query/ask


def test_signed_out_gets_401(client, fake_agent) -> None:
    assert ask(client).status_code == 401


def test_an_admin_cannot_ask(signed_in, fake_agent) -> None:
    assert ask(signed_in("admin")).status_code == 403
    assert fake_agent.calls == []


@pytest.mark.parametrize("question", ["", "  ", "ab", "x" * 2001])
def test_bad_questions_are_422_and_nothing_runs(signed_in, fake_agent, question) -> None:
    assert ask(signed_in("analyst"), question).status_code == 422
    assert fake_agent.calls == []


@pytest.mark.parametrize("role", ["analyst", "reviewer"])
def test_a_successful_run_is_returned_and_saved(signed_in, fake_agent, db, role) -> None:
    client = signed_in(role, name="Ana Analyst")
    response = ask(client)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "success" and body["question"] == QUESTION
    assert body["asked_by_id"] == str(client.user.id) and body["asked_by_name"] == "Ana Analyst"
    assert body["rows"] == [{"country": "France", "n": 10}, {"country": "Germany", "n": 7}]
    assert body["chart"]["kind"] == "bar" and body["finding"] == "Two countries."
    assert body["attempts"][0]["rewritten_sql"].endswith("LIMIT 1000")
    assert body["approval"] is None and body["blocked"] is None and body["error"] is None
    assert [s["id"] for s in body["trail"]] == ["generated", "validated", "approved", "executed"]
    assert body["created_at"].endswith("+00:00")

    run = db.scalars(select(QueryRun)).one()
    assert run.run_id == body["id"] and run.status == "success" and run.completed_at is not None
    assert run.saved_state is None  # nothing to resume after a finished run
    assert db.scalars(select(QueryAttempt)).one().attempt_number == 1


def test_the_run_is_audited_once_without_result_rows(signed_in, fake_agent, db) -> None:
    run_id = ask(signed_in("analyst")).json()["id"]
    entry = db.scalars(select(AuditLog).where(AuditLog.action == "query.completed")).one()
    assert entry.meta == {
        "question": QUESTION,
        "status": "success",
        "sql": "SELECT country, 1 AS n FROM customers LIMIT 1000",
        "row_count": 2,
        "duration_ms": 12,
        "run_id": run_id,
    }
    assert "France" not in str(entry.meta)


def test_a_blocked_query_is_a_200_with_the_reason(signed_in, fake_agent, db) -> None:
    body = ask(signed_in("analyst"), "blocked please").json()
    assert body["status"] == "blocked"
    assert body["blocked"] == {"rule": "Only SELECT statements are allowed.", "explanation": "Only read-only queries can run."}
    assert body["rows"] is None
    assert db.scalars(select(AuditLog).where(AuditLog.action == "query.completed")).one().meta["status"] == "blocked"


def test_a_crash_is_a_failed_run_that_does_not_leak_the_error(signed_in, fake_agent, db) -> None:
    response = ask(signed_in("analyst"), "boom please")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "failed" and body["error"]["title"] == "Unexpected error"
    assert "secret internal detail" not in response.text
    assert db.scalars(select(QueryRun)).one().status == "failed"


def test_a_query_that_needs_approval_is_parked(signed_in, fake_agent, db) -> None:
    body = ask(signed_in("analyst"), "sensitive emails please").json()
    assert body["status"] == "awaiting_approval"
    assert body["approval"]["status"] == "pending" and "customers.email" in body["approval"]["reason"]
    assert body["approval"]["decided_by"] is None and body["rows"] is None

    run = db.scalars(select(QueryRun)).one()
    assert run.saved_state is not None and run.completed_at is None  # parked, so it can resume
    assert db.scalars(select(QueryApproval)).one().status == "pending"
    assert db.scalars(select(AuditLog).where(AuditLog.action == "query.completed")).all() == []  # not finished yet


def test_a_slow_run_answers_202_and_finishes_in_the_background(signed_in, fake_agent, db, monkeypatch) -> None:
    monkeypatch.setattr(query_service, "ASK_WAIT_SECONDS", 0.2)
    fake_agent.delay = 1.0
    client = signed_in("analyst")
    response = ask(client, "sleep a while")
    assert response.status_code == 202
    assert response.json()["status"] == "running"

    body = poll(client, response.json()["id"])
    assert body["status"] == "success"
    assert db.scalars(select(AuditLog).where(AuditLog.action == "query.completed")).one().meta["run_id"] == body["id"]


def test_ask_is_rate_limited(signed_in, fake_agent) -> None:
    client = signed_in("analyst")
    limiter.enabled = True
    limiter.reset()
    codes = [ask(client).status_code for _ in range(11)]
    assert codes[:10] == [200] * 10 and codes[10] == 429


# --------------------------------------------------------------------------- /query/history


def test_history_shows_only_my_questions_newest_first(signed_in, fake_agent) -> None:
    mine, other = signed_in("analyst"), signed_in("analyst")
    for q in ("first question", "second question", "third question"):
        ask(mine, q)
    ask(other, "someone else's question")

    body = mine.get("/query/history").json()
    assert [i["question"] for i in body["items"]] == ["third question", "second question", "first question"]
    assert (body["total"], body["limit"], body["offset"]) == (3, 20, 0)
    assert set(body["items"][0]) == {"id", "question", "asked_by_name", "created_at", "status", "row_count"}
    assert body["items"][0]["row_count"] == 2


def test_history_filters_search_and_paginates(signed_in, fake_agent) -> None:
    client = signed_in("analyst")
    ask(client, "revenue per month")
    ask(client, "blocked 100% request")
    ask(client, "revenue per country")

    assert client.get("/query/history", params={"status": "blocked"}).json()["total"] == 1
    assert client.get("/query/history", params={"search": "REVENUE"}).json()["total"] == 2
    assert client.get("/query/history", params={"search": "100%"}).json()["total"] == 1  # % is not a wildcard
    assert client.get("/query/history", params={"search": "%"}).json()["total"] == 1
    page = client.get("/query/history", params={"limit": 1, "offset": 1}).json()
    assert page["total"] == 3 and [i["question"] for i in page["items"]] == ["blocked 100% request"]


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"offset": -1}])
def test_history_rejects_bad_paging(signed_in, fake_agent, params) -> None:
    assert signed_in("analyst").get("/query/history", params=params).status_code == 422


def test_history_needs_a_signed_in_asker(client, signed_in, fake_agent) -> None:
    assert client.get("/query/history").status_code == 401
    assert signed_in("admin").get("/query/history").status_code == 403


# --------------------------------------------------------------------------- /query/{run_id}


def test_who_may_open_a_run(signed_in, fake_agent) -> None:
    owner, other_analyst, reviewer, admin = signed_in("analyst"), signed_in("analyst"), signed_in("reviewer"), signed_in("admin")
    run_id = ask(owner).json()["id"]

    assert owner.get(f"/query/{run_id}").status_code == 200
    assert reviewer.get(f"/query/{run_id}").status_code == 200
    assert other_analyst.get(f"/query/{run_id}").status_code == 403
    assert admin.get(f"/query/{run_id}").status_code == 403
    assert owner.get("/query/no-such-run").status_code == 404


def test_the_same_run_comes_back_from_get(signed_in, fake_agent) -> None:
    client = signed_in("analyst")
    posted = ask(client).json()
    assert client.get(f"/query/{posted['id']}").json() == posted


# --------------------------------------------------------------------------- persistence helpers


def test_save_attempts_updates_instead_of_duplicating(db, make_user) -> None:
    user = make_user()
    run = query_run_service.create_run(db, "r-1", user.id, "q?")
    attempt = {"sql": "SELECT 1", "rewritten_sql": None, "validation_errors": ["bad"], "execution_error": None}
    query_run_service.save_attempts(db, run, [attempt])
    query_run_service.save_attempts(db, run, [{**attempt, "rewritten_sql": "SELECT 1 LIMIT 1", "validation_errors": []}, {**attempt, "sql": "SELECT 2"}])
    db.commit()

    rows = db.scalars(select(QueryAttempt).order_by(QueryAttempt.attempt_number)).all()
    assert [(r.attempt_number, r.sql, r.rewritten_sql, r.validation_errors) for r in rows] == [
        (1, "SELECT 1", "SELECT 1 LIMIT 1", []),
        (2, "SELECT 2", None, ["bad"]),
    ]


def test_a_finished_state_clears_saved_state_and_sets_completed_at(db, make_user) -> None:
    user = make_user()
    run = query_run_service.create_run(db, "r-2", user.id, "q?")
    run.saved_state = {"parked": True}
    query_run_service.update_run_from_state(db, run, {"status": "awaiting_approval", "trail": []})
    assert run.saved_state == {"parked": True} and run.completed_at is None  # parking keeps it
    query_run_service.update_run_from_state(db, run, {"status": "success", "trail": [], "rows": [{"a": 1}]})
    db.commit()
    assert run.saved_state is None and run.completed_at is not None and run.rows == [{"a": 1}]


def test_missing_values_are_stored_as_sql_null(db, make_user) -> None:
    user = make_user()
    run = query_run_service.create_run(db, "r-3", user.id, "q?")
    query_run_service.update_run_from_state(db, run, {"status": "failed", "trail": [], "rows": None, "error": {"title": "t", "message": "m"}})
    db.commit()
    assert db.connection().exec_driver_sql("SELECT rows IS NULL, chart_spec IS NULL FROM query_runs").one() == (True, True)
