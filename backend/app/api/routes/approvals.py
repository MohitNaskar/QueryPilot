"""Reviewer approvals for queries that read sensitive data or are expensive."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.presenters import approval_to_list_item, run_to_response
from app.auth.dependencies import require_role
from app.database.connection import get_app_session
from app.models.app import QueryApproval, User
from app.schemas.approvals import ApprovalsListResponse, RejectApprovalRequest
from app.schemas.query import QueryRunResponse
from app.services import approval_service, query_run_service, query_service

router = APIRouter(prefix="/approvals", tags=["approvals"])

reviewer_only = require_role("reviewer")  # admins do not approve queries


def _load(db: Session, run_id: str) -> QueryApproval:
    run = query_run_service.get_run_by_run_id(db, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Query not found.")
    approval = approval_service.get_approval_by_run_id(db, run.id)
    if approval is None:
        raise HTTPException(status_code=404, detail="This query does not need approval.")
    return approval


@router.get("", response_model=ApprovalsListResponse)
def list_approvals(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(reviewer_only),
    db: Session = Depends(get_app_session),
) -> ApprovalsListResponse:
    """Queries waiting for a decision, oldest first."""
    approvals, total = approval_service.list_pending_approvals(db, limit, offset)
    return ApprovalsListResponse(items=[approval_to_list_item(a) for a in approvals], total=total)


@router.post("/{run_id}/approve", response_model=QueryRunResponse)
def approve(run_id: str, user: User = Depends(reviewer_only), db: Session = Depends(get_app_session)) -> QueryRunResponse:
    """Approve and run the query. Answers with the finished run."""
    approval = _load(db, run_id)
    state = approval_service.approve(db, approval, user, query_service.get_agent())
    run = approval.query_run
    query_service.finish_run(db, run, state)
    return run_to_response(run)


@router.post("/{run_id}/reject", response_model=QueryRunResponse)
def reject(
    run_id: str,
    body: RejectApprovalRequest,
    user: User = Depends(reviewer_only),
    db: Session = Depends(get_app_session),
) -> QueryRunResponse:
    approval = _load(db, run_id)
    run = approval_service.reject(db, approval, user, body.reason)
    return run_to_response(run)
