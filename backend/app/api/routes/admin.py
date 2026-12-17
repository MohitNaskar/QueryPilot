from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.auth.dependencies import require_admin
from app.database.connection import get_app_session
from app.models.app import User
from app.schemas.admin import ApproveRequest, ChangeRoleRequest, RejectRequest, UserAdminView
from app.services import user_service

# Every endpoint here needs an active admin. The dependency runs before any handler code.
router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


def to_view(user: User) -> UserAdminView:
    return UserAdminView(
        id=user.id,
        name=user.name,
        email=user.email,
        role=user.role,
        status=user.status,
        requested_at=user.created_at,
        reason=user.reason,
        decided_by=user.decided_by.name if user.decided_by else None,
        decided_at=user.decided_at,
        rejection_reason=user.rejection_reason,
        deactivated_at=user.deactivated_at,
    )


def get_target(db: Session, user_id: int) -> User:
    target = user_service.get_user_by_id(db, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found.")
    return target


@router.get("/users", response_model=list[UserAdminView], response_model_by_alias=True)
def list_users(
    status: Literal["pending", "active", "rejected", "deactivated"] | None = None,
    role: Literal["analyst", "reviewer", "admin"] | None = None,
    search: str | None = Query(default=None, max_length=100),
    db: Session = Depends(get_app_session),
):
    return [to_view(u) for u in user_service.list_users(db, status, role, search)]


@router.post("/users/{user_id}/approve", response_model=UserAdminView, response_model_by_alias=True)
def approve(user_id: int, body: ApproveRequest, actor: User = Depends(require_admin), db: Session = Depends(get_app_session)):
    return to_view(user_service.approve_user(db, get_target(db, user_id), body.role, actor))


@router.post("/users/{user_id}/reject", response_model=UserAdminView, response_model_by_alias=True)
def reject(user_id: int, body: RejectRequest, actor: User = Depends(require_admin), db: Session = Depends(get_app_session)):
    return to_view(user_service.reject_user(db, get_target(db, user_id), body.reason, actor))


@router.patch("/users/{user_id}/role", response_model=UserAdminView, response_model_by_alias=True)
def change_role(
    user_id: int, body: ChangeRoleRequest, actor: User = Depends(require_admin), db: Session = Depends(get_app_session)
):
    if user_id == actor.id:
        raise HTTPException(status_code=403, detail="You cannot change your own role.")
    return to_view(user_service.change_role(db, get_target(db, user_id), body.role, actor))


@router.post("/users/{user_id}/deactivate", response_model=UserAdminView, response_model_by_alias=True)
def deactivate(user_id: int, actor: User = Depends(require_admin), db: Session = Depends(get_app_session)):
    if user_id == actor.id:
        raise HTTPException(status_code=403, detail="You cannot deactivate your own account.")
    return to_view(user_service.deactivate_user(db, get_target(db, user_id), actor))


@router.post("/users/{user_id}/reactivate", response_model=UserAdminView, response_model_by_alias=True)
def reactivate(user_id: int, actor: User = Depends(require_admin), db: Session = Depends(get_app_session)):
    return to_view(user_service.reactivate_user(db, get_target(db, user_id), actor))
