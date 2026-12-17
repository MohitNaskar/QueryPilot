"""The /admin endpoints and the account rules behind them, against real PostgreSQL."""

from __future__ import annotations

import threading

import pytest
from sqlalchemy import select

from app.models.app import AuditLog, RefreshToken, User
from app.services import user_service
from app.services.user_service import ServiceError
from tests.auth.conftest import login

# (method, path, body) for every admin endpoint. 999 does not need to exist: access is checked first.
ENDPOINTS = [
    ("GET", "/admin/users", None),
    ("POST", "/admin/users/999/approve", {"role": "analyst"}),
    ("POST", "/admin/users/999/reject", {"reason": "Not a good enough reason."}),
    ("PATCH", "/admin/users/999/role", {"role": "reviewer"}),
    ("POST", "/admin/users/999/deactivate", None),
    ("POST", "/admin/users/999/reactivate", None),
]


def audit(db) -> list[AuditLog]:
    db.expire_all()
    return list(db.scalars(select(AuditLog).order_by(AuditLog.id)))


@pytest.fixture
def admin_client(client, make_user):
    admin = make_user(email="admin@example.com", role="admin", name="Morgan Admin")
    assert login(client, "admin@example.com").status_code == 200
    client.admin = admin
    return client


# --------------------------------------------------------------------------- access control


@pytest.mark.parametrize("role", ["analyst", "reviewer"])
@pytest.mark.parametrize("method,path,body", ENDPOINTS)
def test_non_admins_get_403_everywhere(client, make_user, db, role, method, path, body) -> None:
    target = make_user(email="target@example.com", status="pending")
    make_user(email="who@example.com", role=role)
    login(client, "who@example.com")
    url = path.replace("999", str(target.id))
    response = client.request(method, url, json=body)
    assert response.status_code == 403
    db.expire_all()
    assert db.get(User, target.id).status == "pending"  # nothing changed
    assert audit(db) == []


@pytest.mark.parametrize("method,path,body", ENDPOINTS)
def test_signed_out_gets_401_everywhere(client, method, path, body) -> None:
    assert client.request(method, path, json=body).status_code == 401


@pytest.mark.parametrize("status", ["deactivated", "pending"])
def test_inactive_admin_gets_403(client, make_user, db, status) -> None:
    admin = make_user(email="admin@example.com", role="admin")
    login(client, "admin@example.com")
    admin.status = status
    db.commit()
    assert client.get("/admin/users").status_code == 403


# --------------------------------------------------------------------------- list


def test_list_puts_pending_first_then_newest(admin_client, make_user) -> None:
    make_user(email="old-active@example.com", name="Old Active")
    make_user(email="pending1@example.com", status="pending", name="Pending One")
    make_user(email="rejected@example.com", status="rejected", name="Rejected")
    make_user(email="pending2@example.com", status="pending", name="Pending Two")
    response = admin_client.get("/admin/users")
    assert response.status_code == 200
    emails = [u["email"] for u in response.json()]
    assert emails[:2] == ["pending2@example.com", "pending1@example.com"]  # pending first, newest first
    assert emails[2:] == ["rejected@example.com", "old-active@example.com", "admin@example.com"]


def test_list_uses_the_names_the_frontend_expects(admin_client, make_user) -> None:
    make_user(email="a@example.com", status="pending")
    user = admin_client.get("/admin/users").json()[0]
    assert set(user) == {
        "id", "name", "email", "role", "status", "requestedAt", "reason",
        "decidedBy", "decidedAt", "rejectionReason", "deactivatedAt",
    }
    assert "password" not in str(user).lower() and "hash" not in str(user).lower()


def test_list_filters_and_search(admin_client, make_user) -> None:
    make_user(email="ann@example.com", name="Ann Lee", role="analyst")
    make_user(email="bob@example.com", name="Bob Ray", role="reviewer")
    make_user(email="cat@example.com", name="Cat 100%", status="pending")
    make_user(email="dan@example.com", name="Dan_Under", role="analyst", status="deactivated")

    def emails(query: str) -> set[str]:
        response = admin_client.get(f"/admin/users?{query}")
        assert response.status_code == 200
        return {u["email"] for u in response.json()}

    assert emails("status=pending") == {"cat@example.com"}
    assert emails("role=reviewer") == {"bob@example.com"}
    assert emails("role=analyst&status=active") == {"ann@example.com"}
    assert emails("search=ANN") == {"ann@example.com"}  # case-insensitive, by name
    assert emails("search=bob@exa") == {"bob@example.com"}  # by email
    assert emails("search=%25") == {"cat@example.com"}  # a literal percent sign, not a wildcard
    assert emails("search=_") == {"dan@example.com"}  # a literal underscore, not a wildcard
    assert emails("search=nobody") == set()
    assert admin_client.get("/admin/users?status=bogus").status_code == 422
    assert admin_client.get("/admin/users?role=superuser").status_code == 422


# --------------------------------------------------------------------------- approve and reject


def test_approve(admin_client, make_user, db, new_client) -> None:
    pending = make_user(email="p@example.com", status="pending", name="Pat Pending")
    assert login(new_client(), "p@example.com").status_code == 403  # not yet
    response = admin_client.post(f"/admin/users/{pending.id}/approve", json={"role": "reviewer"})
    assert response.status_code == 200
    body = response.json()
    assert (body["status"], body["role"], body["decidedBy"]) == ("active", "reviewer", "Morgan Admin")
    assert body["decidedAt"]

    db.expire_all()
    user = db.get(User, pending.id)
    assert (user.status, user.role, user.decided_by_id) == ("active", "reviewer", admin_client.admin.id)
    entry = audit(db)[-1]
    assert (entry.action, entry.user_id, entry.user_name, entry.target_id, entry.target_name, entry.detail) == (
        "account.approved", admin_client.admin.id, "Morgan Admin", pending.id, "Pat Pending", "Approved as reviewer",
    )
    # The approved person can now sign in, with the role the admin chose.
    signed_in = login(new_client(), "p@example.com")
    assert signed_in.status_code == 200 and signed_in.json()["role"] == "reviewer"


def test_approve_only_assigns_analyst_or_reviewer(admin_client, make_user, db) -> None:
    pending = make_user(email="p@example.com", status="pending")
    for role in ("admin", "root", "", None):
        response = admin_client.post(f"/admin/users/{pending.id}/approve", json={"role": role})
        assert response.status_code == 422
    assert admin_client.post(f"/admin/users/{pending.id}/approve", json={}).status_code == 422
    db.expire_all()
    assert db.get(User, pending.id).status == "pending" and audit(db) == []


@pytest.mark.parametrize("status", ["active", "rejected", "deactivated"])
def test_approving_a_non_pending_user_is_409(admin_client, make_user, db, status) -> None:
    user = make_user(email="u@example.com", status=status)
    response = admin_client.post(f"/admin/users/{user.id}/approve", json={"role": "analyst"})
    assert response.status_code == 409
    assert audit(db) == []


def test_unknown_user_is_404(admin_client) -> None:
    assert admin_client.post("/admin/users/424242/approve", json={"role": "analyst"}).status_code == 404
    assert admin_client.post("/admin/users/424242/deactivate").status_code == 404


def test_reject(admin_client, make_user, db) -> None:
    pending = make_user(email="p@example.com", status="pending", name="Pat Pending")
    reason = "Please request access through your manager."
    response = admin_client.post(f"/admin/users/{pending.id}/reject", json={"reason": reason})
    assert response.status_code == 200
    assert response.json()["status"] == "rejected" and response.json()["rejectionReason"] == reason

    db.expire_all()
    user = db.get(User, pending.id)
    assert (user.status, user.role, user.rejection_reason, user.decided_by_id) == ("rejected", None, reason, admin_client.admin.id)
    entry = audit(db)[-1]
    assert (entry.action, entry.target_id, entry.detail) == ("account.rejected", pending.id, reason)


def test_reject_needs_a_real_reason(admin_client, make_user) -> None:
    pending = make_user(email="p@example.com", status="pending")
    for reason in ("", "short", "r" * 501):
        assert admin_client.post(f"/admin/users/{pending.id}/reject", json={"reason": reason}).status_code == 422


def test_rejecting_a_non_pending_user_is_409(admin_client, make_user) -> None:
    user = make_user(email="u@example.com", status="active")
    assert admin_client.post(f"/admin/users/{user.id}/reject", json={"reason": "A perfectly fine reason."}).status_code == 409


# --------------------------------------------------------------------------- role


def test_change_role(admin_client, make_user, db) -> None:
    user = make_user(email="u@example.com", role="analyst", name="Una User")
    response = admin_client.patch(f"/admin/users/{user.id}/role", json={"role": "reviewer"})
    assert response.status_code == 200 and response.json()["role"] == "reviewer"
    entry = audit(db)[-1]
    assert (entry.action, entry.target_id, entry.target_name, entry.detail) == (
        "account.role_changed", user.id, "Una User", "analyst → reviewer",
    )


def test_cannot_change_own_role(admin_client, db) -> None:
    response = admin_client.patch(f"/admin/users/{admin_client.admin.id}/role", json={"role": "analyst"})
    assert response.status_code == 403
    assert response.json() == {"detail": "You cannot change your own role."}
    db.expire_all()
    assert db.get(User, admin_client.admin.id).role == "admin" and audit(db) == []


def test_change_role_rules(admin_client, make_user) -> None:
    analyst = make_user(email="a@example.com", role="analyst")
    pending = make_user(email="p@example.com", status="pending")
    deactivated = make_user(email="d@example.com", status="deactivated")
    assert admin_client.patch(f"/admin/users/{analyst.id}/role", json={"role": "analyst"}).status_code == 409  # no change
    assert admin_client.patch(f"/admin/users/{pending.id}/role", json={"role": "analyst"}).status_code == 409
    assert admin_client.patch(f"/admin/users/{deactivated.id}/role", json={"role": "analyst"}).status_code == 409
    assert admin_client.patch(f"/admin/users/{analyst.id}/role", json={"role": "admin"}).status_code == 422  # no promotion to admin


# --------------------------------------------------------------------------- deactivate and reactivate


def test_deactivate_signs_the_user_out(admin_client, make_user, db, new_client) -> None:
    user = make_user(email="u@example.com", name="Una User")
    session = new_client()
    login(session, "u@example.com")
    assert db.scalars(select(RefreshToken).where(RefreshToken.user_id == user.id)).all()

    response = admin_client.post(f"/admin/users/{user.id}/deactivate")
    assert response.status_code == 200
    assert response.json()["status"] == "deactivated" and response.json()["deactivatedAt"]

    db.expire_all()
    assert db.scalars(select(RefreshToken).where(RefreshToken.user_id == user.id)).all() == []
    assert session.post("/auth/refresh").status_code == 401
    assert session.get("/auth/me").status_code == 403  # immediate, even though the access token is still valid
    assert login(new_client(), "u@example.com").status_code == 403
    entry = audit(db)[-1]
    assert (entry.action, entry.target_id, entry.target_name) == ("account.deactivated", user.id, "Una User")


def test_cannot_deactivate_yourself(admin_client, db) -> None:
    response = admin_client.post(f"/admin/users/{admin_client.admin.id}/deactivate")
    assert response.status_code == 403
    db.expire_all()
    assert db.get(User, admin_client.admin.id).status == "active" and audit(db) == []


def test_cannot_deactivate_a_user_who_is_not_active(admin_client, make_user) -> None:
    for status in ("pending", "rejected", "deactivated"):
        user = make_user(email=f"{status}@example.com", status=status)
        assert admin_client.post(f"/admin/users/{user.id}/deactivate").status_code == 409


def test_deactivating_another_admin_is_allowed_while_one_remains(admin_client, make_user) -> None:
    other = make_user(email="admin2@example.com", role="admin")
    assert admin_client.post(f"/admin/users/{other.id}/deactivate").status_code == 200


def test_last_active_admin_cannot_be_deactivated(db, make_user) -> None:
    """Through the API an admin can only deactivate *another* admin, so this guard matters when the
    caller is not an admin (a bug elsewhere) or when two admins act at the same moment."""
    only_admin = make_user(email="admin@example.com", role="admin")
    analyst = make_user(email="a@example.com", role="analyst")
    with pytest.raises(ServiceError) as error:
        user_service.deactivate_user(db, only_admin, analyst)
    assert (error.value.status_code, error.value.message) == (403, "Cannot deactivate the last active admin.")
    db.expire_all()
    assert db.get(User, only_admin.id).status == "active" and audit(db) == []


def test_last_admin_cannot_be_demoted(db, make_user) -> None:
    only_admin = make_user(email="admin@example.com", role="admin")
    reviewer = make_user(email="r@example.com", role="reviewer")
    with pytest.raises(ServiceError) as error:
        user_service.change_role(db, only_admin, "analyst", reviewer)
    assert error.value.status_code == 403


def test_two_admins_cannot_remove_each_other_at_the_same_time(session_factory, make_user, db) -> None:
    """Both requests see two active admins; the row locks make the second one see the first one's result."""
    a = make_user(email="a@example.com", role="admin")
    b = make_user(email="b@example.com", role="admin")
    barrier = threading.Barrier(2)
    outcomes: list[str] = []

    def deactivate(actor_id: int, target_id: int) -> None:
        with session_factory() as session:
            actor, target = session.get(User, actor_id), session.get(User, target_id)
            barrier.wait()
            try:
                user_service.deactivate_user(session, target, actor)
                outcomes.append("deactivated")
            except ServiceError as error:
                outcomes.append(f"refused {error.status_code}")

    threads = [threading.Thread(target=deactivate, args=(a.id, b.id)), threading.Thread(target=deactivate, args=(b.id, a.id))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    db.expire_all()
    assert user_service.count_active_admins(db) >= 1, outcomes
    assert sorted(outcomes) == ["deactivated", "refused 403"], outcomes


def test_reactivate(admin_client, make_user, db) -> None:
    user = make_user(email="u@example.com", status="deactivated", name="Una User")
    response = admin_client.post(f"/admin/users/{user.id}/reactivate")
    assert response.status_code == 200
    assert response.json()["status"] == "active" and response.json()["deactivatedAt"] is None
    entry = audit(db)[-1]
    assert (entry.action, entry.target_id) == ("account.reactivated", user.id)


@pytest.mark.parametrize("status", ["active", "pending", "rejected"])
def test_reactivating_a_user_who_is_not_deactivated_is_409(admin_client, make_user, status) -> None:
    user = make_user(email="u@example.com", status=status)
    assert admin_client.post(f"/admin/users/{user.id}/reactivate").status_code == 409


def test_every_admin_action_is_audited_in_order(admin_client, make_user, db) -> None:
    pending = make_user(email="p@example.com", status="pending")
    admin_client.post(f"/admin/users/{pending.id}/approve", json={"role": "analyst"})
    admin_client.patch(f"/admin/users/{pending.id}/role", json={"role": "reviewer"})
    admin_client.post(f"/admin/users/{pending.id}/deactivate")
    admin_client.post(f"/admin/users/{pending.id}/reactivate")
    assert [e.action for e in audit(db)] == [
        "account.approved", "account.role_changed", "account.deactivated", "account.reactivated",
    ]
