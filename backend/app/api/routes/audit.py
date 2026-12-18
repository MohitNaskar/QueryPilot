"""The audit log. Reviewers see query activity only; admins see everything."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.presenters import audit_to_response
from app.auth.dependencies import require_role
from app.database.connection import get_app_session
from app.models.app import User
from app.schemas.audit import AuditListResponse
from app.services import audit_service

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("", response_model=AuditListResponse)
def list_audit(
    action: str | None = Query(default=None, pattern=r"^[a-z_]+(\.[a-z_]+)?$", max_length=50),
    search: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(require_role("reviewer", "admin")),
    db: Session = Depends(get_app_session),
) -> AuditListResponse:
    entries, total = audit_service.list_entries(
        db, query_only=user.role == "reviewer", action=action, search=search, limit=limit, offset=offset
    )
    return AuditListResponse(items=[audit_to_response(e) for e in entries], total=total, limit=limit, offset=offset)
