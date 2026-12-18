"""Reviewer approvals: listing, approving (and resuming the agent), rejecting, and every refusal."""

from __future__ import annotations

import threading

import pytest
from sqlalchemy import select, update

from app.models.app import AuditLog, QueryApproval, QueryRun

SENSITIVE = "sensitive emails please"


def ask(client, question=SENSITIVE):
    response = client.post("/query/ask", json={"question": question})
    assert response.status_code == 200, response.text
    return response.json()["id"]


def approve(client, run_id):
    return client.post(f"/approvals/{run_id}/approve")


def reject(client, run_id, reason="Not needed for this analysis."):
    return client.post(f"/approvals/{run_id}/reject", json={"reason": reason})


@pytest.fixture
def parked(signed_in, fake_agent):
    """An analyst's query waiting for approval, and a reviewer who is not its author."""
    analyst = signed_in("analyst", name="Ana Analyst")
    reviewer = signed_in("reviewer", name="Rita Reviewer")
    return analyst, reviewer, ask(analyst)


# --------------------------------------------------------------------------- list


def test_only_reviewers_can_list(client, signed_in, fake_agent) -> None:
    assert client.get("/approvals").status_code == 401
    assert signed_in("analyst").get("/approvals").status_code == 403
    assert signed_in("admin").get("/approvals").status_code == 403
    assert signed_in("reviewer").get("/approvals").status_code == 200


def test_the_list_shows_pending_items_oldest_first(signed_in, fake_agent) -> None:
    analyst, reviewer = signed_in("analyst", name="Ana Analyst"), signed_in("reviewer")
    first, second = ask(analyst, "sensitive one"), ask(analyst, "sensitive two")
    ask(analyst, "a normal question")  # does not need approval

    body = reviewer.get("/approvals").json()
    assert body["total"] == 2 and [i["run_id"] for i in body["items"]] == [first, second]
    item = body["items"][0]
    assert set(item) == {"run_id", "question", "requested_by", "requested_at", "sql", "reason", "estimate", "sensitive_columns"}
    assert item["requested_by"] == "Ana Analyst" and item["sensitive_columns"] == ["customers.email"]
    assert item["sql"] == "SELECT id, email FROM customers LIMIT 1000"
    assert "customers.email" in item["reason"] and set(item["estimate"]) == {"rows_scanned", "plan_cost", "estimated_seconds"}

    approve(reviewer, first)
    assert [i["run_id"] for i in reviewer.get("/approvals").json()["items"]] == [second]  # decided ones leave the list


# --------------------------------------------------------------------------- approve


def test_approving_runs_the_query_and_records_everything(parked, fake_agent, db) -> None:
    analyst, reviewer, run_id = parked
    response = approve(reviewer, run_id)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "success" and body["rows"] and body["finding"]
    assert body["approval"]["status"] == "approved" and body["approval"]["decided_by"] == "Rita Reviewer"
    assert body["approval"]["decided_at"]
    approved_step = next(s for s in body["trail"] if s["id"] == "approved")
    assert approved_step["state"] == "done" and approved_step["summary"] == "Approved by Rita Reviewer"
    assert analyst.get(f"/query/{run_id}").json()["status"] == "success"  # the requester can open the answer

    resumed = fake_agent.calls[-1]
    assert resumed["approval_granted"] is True and resumed["skip_to_execution"] is True
    run = db.scalars(select(QueryRun)).one()
    assert run.saved_state is None and run.completed_at is not None

    approved = db.scalars(select(AuditLog).where(AuditLog.action == "query.approved")).one()
    assert approved.user_id == reviewer.user.id and approved.target_id == analyst.user.id
    assert approved.meta == {"run_id": run_id, "question": SENSITIVE}
    completed = db.scalars(select(AuditLog).where(AuditLog.action == "query.completed")).one()
    assert completed.user_id == analyst.user.id and completed.meta["status"] == "success"  # credited to the requester


def test_a_reviewer_cannot_approve_their_own_query(signed_in, fake_agent, db) -> None:
    reviewer = signed_in("reviewer")
    run_id = ask(reviewer)
    assert approve(reviewer, run_id).status_code == 403
    assert reject(reviewer, run_id).status_code == 403
    assert db.scalars(select(QueryApproval)).one().status == "pending"
    assert db.scalars(select(QueryRun)).one().status == "awaiting_approval"
    assert len(fake_agent.calls) == 1  # never resumed


def test_analysts_admins_and_signed_out_users_cannot_decide(parked, client, signed_in) -> None:
    _, _, run_id = parked
    assert approve(client, run_id).status_code == 401
    for role in ("analyst", "admin"):
        other = signed_in(role)
        assert approve(other, run_id).status_code == 403
        assert reject(other, run_id).status_code == 403


def test_unknown_runs_and_runs_without_approval_are_404(signed_in, fake_agent) -> None:
    analyst, reviewer = signed_in("analyst"), signed_in("reviewer")
    plain = ask(analyst, "a normal question")
    assert approve(reviewer, "no-such-run").status_code == 404
    assert approve(reviewer, plain).status_code == 404
    assert reject(reviewer, plain).status_code == 404


def test_a_query_can_only_be_decided_once(parked, fake_agent) -> None:
    _, reviewer, run_id = parked
    assert approve(reviewer, run_id).status_code == 200
    assert approve(reviewer, run_id).status_code == 409
    assert reject(reviewer, run_id).status_code == 409
    assert sum(1 for c in fake_agent.calls if c["skip_to_execution"]) == 1


def test_two_reviewers_approving_at_once_run_it_once(parked, signed_in, fake_agent) -> None:
    _, first, run_id = parked
    second = signed_in("reviewer")
    results: list[int] = []
    barrier = threading.Barrier(2)

    def go(client) -> None:
        barrier.wait()
        results.append(approve(client, run_id).status_code)

    threads = [threading.Thread(target=go, args=(c,)) for c in (first, second)]
    [t.start() for t in threads]
    [t.join(timeout=30) for t in threads]
    assert sorted(results) == [200, 409]
    assert sum(1 for c in fake_agent.calls if c["skip_to_execution"]) == 1


def test_a_run_that_is_no_longer_waiting_is_409(parked, db) -> None:
    _, reviewer, run_id = parked
    db.execute(update(QueryRun).where(QueryRun.run_id == run_id).values(status="failed"))
    db.commit()
    assert approve(reviewer, run_id).status_code == 409


@pytest.mark.parametrize(
    "tampered_sql",
    ["DELETE FROM customers", "SELECT id FROM orders LIMIT 1000"],  # invalid; valid but not what the reviewer was shown
)
def test_a_tampered_parked_query_is_blocked_and_never_run(parked, fake_agent, db, tampered_sql) -> None:
    _, reviewer, run_id = parked
    run = db.scalars(select(QueryRun)).one()
    state = dict(run.saved_state)
    state["validation_result"] = {**state["validation_result"], "sql": tampered_sql}
    run.saved_state = state
    db.commit()

    body = approve(reviewer, run_id).json()
    assert body["status"] == "blocked" and body["rows"] is None
    assert not any(c["skip_to_execution"] for c in fake_agent.calls)  # the agent was not resumed
    assert "DELETE" not in str(body)


def test_the_run_identity_comes_from_the_database_not_the_stored_state(parked, fake_agent, db) -> None:
    analyst, reviewer, run_id = parked
    run = db.scalars(select(QueryRun)).one()
    run.saved_state = {**run.saved_state, "user_id": 999_999, "run_id": "forged"}
    db.commit()
    assert approve(reviewer, run_id).status_code == 200
    resumed = fake_agent.calls[-1]
    assert (resumed["run_id"], resumed["user_id"]) == (run_id, analyst.user.id)


def test_an_approved_query_that_then_fails_is_a_failed_run(signed_in, fake_agent, db) -> None:
    analyst, reviewer = signed_in("analyst"), signed_in("reviewer")
    run_id = ask(analyst, "sensitive execfail")
    body = approve(reviewer, run_id).json()
    assert body["status"] == "failed" and body["approval"]["status"] == "approved"  # the decision stands
    assert db.scalars(select(QueryRun)).one().saved_state is None


def test_a_crash_while_resuming_is_a_failed_run_without_leaking(signed_in, fake_agent) -> None:
    analyst, reviewer = signed_in("analyst"), signed_in("reviewer")
    run_id = ask(analyst, "sensitive resumecrash")
    response = approve(reviewer, run_id)
    assert response.status_code == 200 and response.json()["status"] == "failed"
    assert "secret internal detail" not in response.text


# --------------------------------------------------------------------------- reject


def test_rejecting_finishes_the_run_and_records_the_reason(parked, fake_agent, db) -> None:
    analyst, reviewer, run_id = parked
    response = reject(reviewer, run_id, "Customer emails are not needed for this.")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "rejected" and body["rows"] is None
    assert body["approval"]["status"] == "rejected"
    assert body["approval"]["rejection_reason"] == "Customer emails are not needed for this."
    assert body["approval"]["decided_by"] == "Rita Reviewer"
    steps = {s["id"]: s for s in body["trail"]}
    assert steps["approved"]["state"] == "rejected" and steps["executed"]["state"] == "skipped"

    run = db.scalars(select(QueryRun)).one()
    assert run.saved_state is None and run.completed_at is not None
    assert len(fake_agent.calls) == 1  # the agent never resumed
    entry = db.scalars(select(AuditLog).where(AuditLog.action == "query.rejected")).one()
    assert entry.user_id == reviewer.user.id and entry.target_id == analyst.user.id
    assert entry.meta == {"run_id": run_id, "question": SENSITIVE, "reason": "Customer emails are not needed for this."}
    assert analyst.get(f"/query/{run_id}").json()["approval"]["rejection_reason"]  # the requester sees why


@pytest.mark.parametrize("reason", ["", "too short", " " * 20, "x" * 501])
def test_a_rejection_needs_a_reason_of_10_to_500_characters(parked, reason) -> None:
    _, reviewer, run_id = parked
    assert reject(reviewer, run_id, reason).status_code == 422
    assert reviewer.get("/approvals").json()["total"] == 1


def test_a_rejected_query_cannot_be_approved(parked) -> None:
    _, reviewer, run_id = parked
    assert reject(reviewer, run_id).status_code == 200
    assert approve(reviewer, run_id).status_code == 409
