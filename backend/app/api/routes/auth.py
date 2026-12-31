from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.rate_limit import limiter
from app.auth.dependencies import get_current_user
from app.auth.hashing import dummy_hash, hash_password, verify_password
from app.auth.tokens import (
    REFRESH_COOKIE,
    clear_auth_cookies,
    create_access_token,
    create_refresh_token,
    hash_refresh_token,
    refresh_token_expiry,
    set_access_cookie,
    set_refresh_cookie,
)
from app.database.connection import get_app_session
from app.models.app import User
from app.schemas.auth import (
    AuthResponse,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    MessageResponse,
    ResetPasswordRequest,
    SignUpRequest,
    SignUpResponse,
    TokenRefreshResponse,
    UpdateMeRequest,
)
from app.services import audit_service, user_service
from app.services.email_service import get_email_sender
from app.services.password_reset_service import request_reset, reset_password
from app.services.user_service import ServiceError

router = APIRouter(prefix="/auth", tags=["auth"])

INVALID_CREDENTIALS = "Incorrect email or password."


def _issue_session(db: Session, response: Response, user: User) -> None:
    """Create a new access token and refresh token for the user and set both cookies."""
    raw, hashed = create_refresh_token()
    user_service.create_refresh_token(db, user.id, hashed, refresh_token_expiry())
    db.commit()
    set_access_cookie(response, create_access_token(user))
    set_refresh_cookie(response, raw)


@router.post("/signup", status_code=201, response_model=SignUpResponse)
@limiter.limit("5/minute")
def signup(request: Request, body: SignUpRequest, db: Session = Depends(get_app_session)) -> SignUpResponse:
    password_hash = hash_password(body.password)
    user = user_service.create_pending_user(db, body.name, body.email, password_hash, body.reason)
    # The person has no session yet, so they are both the actor and the subject of this entry.
    audit_service.write(db, user, audit_service.ACCOUNT_SIGNUP)
    db.commit()
    return SignUpResponse(id=user.id, name=user.name, email=user.email, status=user.status)


@router.post("/login", response_model=AuthResponse)
@limiter.limit("10/minute")
def login(request: Request, response: Response, body: LoginRequest, db: Session = Depends(get_app_session)):
    user = user_service.get_user_by_email(db, body.email)
    # Always verify, even for an unknown email, so the response time does not reveal which emails exist.
    password_ok = verify_password(body.password, user.password_hash if user else dummy_hash())
    if user is None or not password_ok:
        return JSONResponse(status_code=401, content={"detail": INVALID_CREDENTIALS})

    if user.status == "pending":
        return JSONResponse(status_code=403, content={"detail": "Your account is awaiting admin approval."})
    if user.status == "rejected":
        content = {"detail": "Your access request was not approved."}
        if user.rejection_reason:
            content["rejection_reason"] = user.rejection_reason
        return JSONResponse(status_code=403, content=content)
    if user.status == "deactivated":
        return JSONResponse(status_code=403, content={"detail": "Your account has been deactivated."})

    user_service.delete_expired_refresh_tokens(db, user.id)
    _issue_session(db, response, user)
    return AuthResponse(id=user.id, name=user.name, email=user.email, role=user.role, status=user.status)


@router.post("/refresh", response_model=TokenRefreshResponse)
def refresh(request: Request, response: Response, db: Session = Depends(get_app_session)):
    raw = request.cookies.get(REFRESH_COOKIE)
    if not raw:
        return JSONResponse(status_code=401, content={"detail": "Not signed in."})
    stored = user_service.get_refresh_token(db, hash_refresh_token(raw))
    expired_or_unknown = JSONResponse(status_code=401, content={"detail": "Session expired. Sign in again."})
    if stored is None:
        return expired_or_unknown
    # Rotation: a refresh token works once. Whoever presents it must delete it, or lose the race.
    if not user_service.delete_refresh_token(db, stored):
        db.rollback()
        return expired_or_unknown
    if stored.expires_at <= datetime.now(UTC):
        db.commit()
        return expired_or_unknown
    user = user_service.get_user_by_id(db, stored.user_id)
    if user is None:
        db.commit()
        return expired_or_unknown
    if user.status != "active":
        db.commit()
        return JSONResponse(status_code=403, content={"detail": "This account is not active."})

    _issue_session(db, response, user)
    return TokenRefreshResponse(id=user.id, name=user.name, email=user.email, role=user.role, status=user.status)


@router.post("/logout", status_code=204)
def logout(user: User = Depends(get_current_user), db: Session = Depends(get_app_session)) -> Response:
    user_service.delete_all_refresh_tokens(db, user.id)
    db.commit()
    response = Response(status_code=204)
    clear_auth_cookies(response)
    return response


@router.get("/me", response_model=AuthResponse)
def me(user: User = Depends(get_current_user)) -> AuthResponse:
    return AuthResponse(id=user.id, name=user.name, email=user.email, role=user.role, status=user.status)


@router.patch("/me", response_model=AuthResponse)
def update_me(
    body: UpdateMeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_app_session),
) -> AuthResponse:
    user.name = body.name
    db.commit()
    return AuthResponse(id=user.id, name=user.name, email=user.email, role=user.role, status=user.status)


@router.post("/change-password", response_model=MessageResponse)
def change_password(
    body: ChangePasswordRequest,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_app_session),
):
    if not verify_password(body.current_password, user.password_hash):
        raise ServiceError(400, "Current password is incorrect.")
    user.password_hash = hash_password(body.new_password)
    # Sign out every other device. This device gets a fresh session so the user stays signed in here.
    user_service.delete_all_refresh_tokens(db, user.id)
    audit_service.write(db, user, audit_service.ACCOUNT_PASSWORD_CHANGED)
    _issue_session(db, response, user)
    return MessageResponse(message="Password changed.")


_RESET_SENT = "If that email has an account, we've sent a reset link."
_RESET_DONE = "Password changed. Sign in with your new password."


@router.post("/forgot-password", response_model=MessageResponse)
@limiter.limit("5/minute")
def forgot_password(
    request: Request,
    body: ForgotPasswordRequest,
    db: Session = Depends(get_app_session),
) -> MessageResponse:
    request_reset(db, body.email, get_email_sender())
    return MessageResponse(message=_RESET_SENT)


@router.post("/reset-password", response_model=MessageResponse)
@limiter.limit("10/minute")
def reset_password_route(
    request: Request,
    body: ResetPasswordRequest,
    db: Session = Depends(get_app_session),
) -> MessageResponse:
    try:
        reset_password(db, body.token, body.new_password)
    except ValueError as err:
        raise ServiceError(400, str(err)) from err
    return MessageResponse(message=_RESET_DONE)
