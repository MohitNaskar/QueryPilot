"""POST /query/validate: authentication, the always-200 contract and the response shape."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models.app import User
from app.security.policy import MAX_SQL_LENGTH
from tests.conftest import login


def post(client, sql):
    return client.post("/query/validate", json={"sql": sql})


@pytest.fixture
def analyst_client(client, make_user):
    make_user(email="ana@example.com", role="analyst")
    assert login(client, "ana@example.com").status_code == 200
    return client


def test_signed_out_gets_401(client) -> None:
    assert post(client, "SELECT 1").status_code == 401


def test_deactivated_account_gets_403(analyst_client, db) -> None:
    user = db.scalars(select(User).where(User.email == "ana@example.com")).one()
    user.status = "deactivated"
    db.commit()
    assert post(analyst_client, "SELECT 1").status_code == 403


@pytest.mark.parametrize("role", ["analyst", "reviewer", "admin"])
def test_every_active_role_can_validate(client, make_user, role) -> None:
    make_user(email="who@example.com", role=role)
    login(client, "who@example.com")
    response = post(client, "SELECT id FROM orders")
    assert response.status_code == 200 and response.json()["valid"] is True


def test_a_valid_query_response(analyst_client) -> None:
    response = post(analyst_client, "SELECT id, email FROM customers WHERE country = 'France'")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"valid", "sql", "errors", "warnings", "sensitive_columns", "needs_approval", "cost_estimate"}
    assert body["valid"] is True and body["errors"] == []
    assert body["sql"] == "SELECT id, email FROM customers WHERE country = 'France' LIMIT 1000"
    assert body["sensitive_columns"] == ["customers.email"] and body["needs_approval"] is True
    assert set(body["cost_estimate"]) == {"rows_scanned", "plan_cost", "estimated_seconds"}
    assert body["cost_estimate"]["rows_scanned"] == 2000
    assert any("LIMIT 1000 added" in w for w in body["warnings"])


def test_an_invalid_query_is_a_200_with_reasons(analyst_client) -> None:
    response = post(analyst_client, "DELETE FROM customers")
    assert response.status_code == 200
    assert response.json() == {
        "valid": False,
        "sql": None,
        "errors": ["Only SELECT statements are allowed. Got: Delete."],
        "warnings": [],
        "sensitive_columns": [],
        "needs_approval": False,
        "cost_estimate": None,
    }


@pytest.mark.parametrize(
    "sql",
    ["DROP TABLE customers", "SELECT * FRUM customers", "SELECT pg_sleep(10)", "SELECT 1; SELECT 2", "   ", ";", "💥", "SELECT * FROM users"],
)
def test_invalid_sql_is_never_a_422_or_a_500(analyst_client, sql) -> None:
    response = post(analyst_client, sql)
    assert response.status_code == 200
    assert response.json()["valid"] is False and response.json()["sql"] is None


def test_a_malformed_body_is_a_422(analyst_client) -> None:
    assert analyst_client.post("/query/validate", json={}).status_code == 422
    assert analyst_client.post("/query/validate", json={"sql": ""}).status_code == 422
    assert analyst_client.post("/query/validate", json={"sql": 5}).status_code == 422
    assert analyst_client.post("/query/validate", json={"sql": "x" * (MAX_SQL_LENGTH + 1)}).status_code == 422
    assert analyst_client.post("/query/validate", content=b"not json", headers={"content-type": "application/json"}).status_code == 422
    assert post(analyst_client, "x" * MAX_SQL_LENGTH).status_code == 200  # exactly the limit is fine


def test_the_origin_check_applies_to_validation_too(analyst_client) -> None:
    response = analyst_client.post("/query/validate", json={"sql": "SELECT 1"}, headers={"Origin": "https://evil.example"})
    assert response.status_code == 403


def test_get_is_not_a_way_to_validate(analyst_client) -> None:
    # /query/validate is POST-only; a GET is read as a run id (/query/{run_id}) and finds nothing.
    assert analyst_client.get("/query/validate").status_code == 404
