import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.orm import Session

from app.api.presenters import run_to_response, run_to_summary
from app.api.rate_limit import limiter
from app.auth.dependencies import get_current_user, require_role
from app.database.connection import get_app_session
from app.models.app import User
from app.schemas.query import (
    AskRequest,
    CostEstimateSchema,
    HistoryResponse,
    QueryRunResponse,
    ValidateRequest,
    ValidateResponse,
)
from app.security import validate
from app.services import audit_service, query_run_service, query_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/query", tags=["query"])

# Admins manage accounts and the audit log; they do not ask or view questions.
asker = require_role("analyst", "reviewer")


@router.post("/ask", response_model=QueryRunResponse)
@limiter.limit("10/minute")
def ask(
    request: Request,
    body: AskRequest,
    response: Response,
    user: User = Depends(asker),
    db: Session = Depends(get_app_session),
) -> QueryRunResponse:
    """Ask a question in plain language.

    Answers 200 with the finished run. If the agent needs longer than the wait limit, answers 202 with
    the run as 'running'; it keeps going in the background and the client polls GET /query/{run_id}.
    A run that needs a reviewer comes back finished as 'awaiting_approval'.
    """
    run = query_service.start_run(db, body.question, user.id)
    future = query_service.submit_run(run.run_id, body.question, user.id, user.role)
    try:
        future.result(timeout=query_service.ASK_WAIT_SECONDS)
    except TimeoutError:
        response.status_code = 202
    except Exception as error:  # the worker records its own failures; the run is read back below
        logger.warning("Run %s ended with %s.", run.run_id, type(error).__name__)
    db.expire_all()  # the worker saved the outcome in its own session
    run = query_run_service.get_run_by_run_id(db, run.run_id)
    return run_to_response(run)


@router.get("/history", response_model=HistoryResponse)
def history(
    status: str | None = Query(default=None, max_length=30),
    search: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(asker),
    db: Session = Depends(get_app_session),
) -> HistoryResponse:
    """The signed-in user's own questions, newest first."""
    runs, total = query_run_service.list_runs(db, user.id, status, search, limit, offset)
    return HistoryResponse(items=[run_to_summary(r) for r in runs], total=total, limit=limit, offset=offset)


@router.get("/{run_id}", response_model=QueryRunResponse)
def get_run(run_id: str, user: User = Depends(asker), db: Session = Depends(get_app_session)) -> QueryRunResponse:
    """One run: its owner can open it, and so can a reviewer."""
    run = query_run_service.get_run_by_run_id(db, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Query not found.")
    if run.user_id != user.id and user.role != "reviewer":
        raise HTTPException(status_code=403, detail="You do not have access to this query.")
    return run_to_response(run)



@router.post("/{run_id}/cancel", response_model=QueryRunResponse)
def cancel(
    run_id: str,
    user: User = Depends(asker),
    db: Session = Depends(get_app_session),
) -> QueryRunResponse:
    """Cancel a running or awaiting-approval query. Only the owner may cancel their own query."""
    run = query_run_service.get_run_by_run_id(db, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Query not found.")
    if run.user_id != user.id:
        raise HTTPException(status_code=403, detail="You do not have access to this query.")
    if run.status not in ("running", "awaiting_approval"):
        raise HTTPException(status_code=409, detail="Only running or awaiting_approval queries can be cancelled.")

    if run.approval is not None and run.approval.status == "pending":
        run.approval.status = "rejected"
        run.approval.decided_by_id = user.id
        run.approval.decided_at = query_run_service.now()
        run.approval.rejection_reason = "Cancelled by requester"

    run.status = "cancelled"
    run.completed_at = query_run_service.now()
    run.saved_state = None

    audit_service.write(
        db, user, audit_service.QUERY_CANCELLED,
        meta={"run_id": run.run_id, "question": run.question},
    )
    db.commit()
    run = query_run_service.get_run_by_run_id(db, run_id)
    return run_to_response(run)


@router.post("/validate", response_model=ValidateResponse)
def validate_sql(body: ValidateRequest, user: User = Depends(get_current_user)) -> ValidateResponse:
    """Check a SQL string without running it.

    Always answers 200: an invalid query is a normal result (valid=false with the reasons), not an error.
    A 422 only means the request body itself was malformed (missing, empty or too long).
    """
    result = validate(body.sql)
    estimate = result.cost_estimate
    return ValidateResponse(
        valid=result.valid,
        sql=result.sql,
        errors=result.errors,
        warnings=result.warnings,
        sensitive_columns=result.sensitive_columns,
        needs_approval=result.needs_approval,
        cost_estimate=(
            CostEstimateSchema(
                rows_scanned=estimate.rows_scanned,
                plan_cost=estimate.plan_cost,
                estimated_seconds=estimate.estimated_seconds,
            )
            if estimate
            else None
        ),
    )
