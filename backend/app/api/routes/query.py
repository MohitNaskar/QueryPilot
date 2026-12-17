from fastapi import APIRouter, Depends

from app.auth.dependencies import get_current_user
from app.models.app import User
from app.schemas.query import CostEstimateSchema, ValidateRequest, ValidateResponse
from app.security import validate

router = APIRouter(prefix="/query", tags=["query"])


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
