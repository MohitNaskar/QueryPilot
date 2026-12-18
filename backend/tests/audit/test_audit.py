"""GET /audit: who sees what, filters, paging, and what the entries do (and do not) contain."""

from __future__ import annotations

import pytest

from tests.approvals.test_approvals import approve, ask, reject


@pytest.fixture
def activity(signed_in, fake_agent):
    """A mix of account and query entries: an approval, a rejection, a normal run and an admin action."""
    admin = signed_in("admin", name="Ada Admin")
    analyst, reviewer = signed_in("analyst", name="Ana Analyst"), signed_in("reviewer", name="Rita Reviewer")
    approve(reviewer, ask(analyst, "sensitive one"))
    reject(reviewer, ask(analyst, "sensitive two"))
    ask(analyst, "a plain question")
    target = signed_in("analyst", name="Target").user
    assert admin.post(f"/admin/users/{target.id}/deactivate").status_code == 200
    return admin, analyst, reviewer


def actions(response) -> list[str]:
    return [i["action"] for i in response.json()["items"]]


def test_signed_out_and_analysts_are_refused(client, signed_in) -> None:
    assert client.get("/audit").status_code == 401
    assert signed_in("analyst").get("/audit").status_code == 403


def test_an_admin_sees_account_and_query_entries(activity) -> None:
    admin, _, _ = activity
    response = admin.get("/audit")
    assert response.status_code == 200
    found = set(actions(response))
    assert {"account.deactivated", "query.completed", "query.approved", "query.rejected"} <= found
    assert response.json()["total"] == len(response.json()["items"])


def test_a_reviewer_sees_query_entries_only(activity) -> None:
    _, _, reviewer = activity
    found = actions(reviewer.get("/audit"))
    assert found and all(a.startswith("query.") for a in found)
    assert actions(reviewer.get("/audit", params={"action": "account"})) == []  # cannot filter their way to them


def test_entries_are_newest_first_and_shaped_for_the_frontend(activity) -> None:
    admin, _, _ = activity
    items = admin.get("/audit").json()["items"]
    assert [i["at"] for i in items] == sorted((i["at"] for i in items), reverse=True)
    assert [i["id"] for i in items] == sorted((i["id"] for i in items), key=int, reverse=True)
    completed = next(i for i in items if i["action"] == "query.completed")
    assert set(completed) == {"id", "at", "user_id", "user_name", "action", "target_id", "target_name", "detail", "meta"}
    assert set(completed["meta"]) == {"question", "status", "sql", "row_count", "duration_ms", "run_id"}
    account = next(i for i in items if i["action"] == "account.deactivated")
    assert account["meta"] is None and account["target_name"] == "Target"


def test_filter_by_family_and_exact_action(activity) -> None:
    admin, _, _ = activity
    assert set(actions(admin.get("/audit", params={"action": "query"}))) <= {"query.completed", "query.approved", "query.rejected"}
    assert set(actions(admin.get("/audit", params={"action": "account"}))) == {"account.deactivated"}
    assert set(actions(admin.get("/audit", params={"action": "query.rejected"}))) == {"query.rejected"}


@pytest.mark.parametrize("action", ["Query", "query.", "q;DROP", "a.b.c", "x" * 51])
def test_an_odd_action_filter_is_422(activity, action) -> None:
    admin, _, _ = activity
    assert admin.get("/audit", params={"action": action}).status_code == 422


def test_search_matches_the_user_or_the_question(activity) -> None:
    admin, _, _ = activity
    by_question = admin.get("/audit", params={"search": "SENSITIVE ONE"}).json()["items"]
    assert by_question and all("sensitive one" in i["meta"]["question"] for i in by_question)
    assert {i["user_name"] for i in admin.get("/audit", params={"search": "rita"}).json()["items"]} == {"Rita Reviewer"}
    assert admin.get("/audit", params={"search": "%"}).json()["total"] == 0  # % is not a wildcard


def test_paging(activity) -> None:
    admin, _, _ = activity
    everything = admin.get("/audit").json()
    page = admin.get("/audit", params={"limit": 2, "offset": 1}).json()
    assert page["total"] == everything["total"] and (page["limit"], page["offset"]) == (2, 1)
    assert [i["id"] for i in page["items"]] == [i["id"] for i in everything["items"][1:3]]
    for params in ({"limit": 0}, {"limit": 201}, {"offset": -1}):
        assert admin.get("/audit", params=params).status_code == 422


def test_entries_never_contain_result_rows(activity) -> None:
    admin, _, _ = activity
    assert "France" not in admin.get("/audit").text  # the fake agent's result rows
