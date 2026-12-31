import logging
import threading
import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.api.rate_limit import limiter
from app.api.routes import admin, approvals, audit, auth, query, schema
from app.core.config import settings
from app.services.user_service import ServiceError

logger = logging.getLogger(__name__)

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


# ---------------------------------------------------------------------------
# Stale / stuck run helpers


def _cleanup_stale_runs() -> None:
    """On startup: mark any run stuck in 'running' as failed — they were interrupted by a restart."""
    from datetime import UTC, datetime

    from sqlalchemy import update

    from app.database.connection import get_app_sessionmaker
    from app.models.app import QueryRun

    Session = get_app_sessionmaker()
    with Session() as db:
        result = db.execute(
            update(QueryRun)
            .where(QueryRun.status == "running")
            .values(
                status="failed",
                completed_at=datetime.now(UTC),
                saved_state=None,
                error={"title": "Server restarted", "message": "Interrupted by a server restart."},
            )
        )
        db.commit()
    logger.info("Startup: cleaned up %d stale running run(s).", result.rowcount)

    # Clean up used/expired password reset tokens on startup (best-effort — table may not exist yet).
    try:
        from app.services.password_reset_service import delete_expired_reset_tokens
        with Session() as db:
            deleted = delete_expired_reset_tokens(db)
        if deleted:
            logger.info("Startup: deleted %d used/expired password reset token(s).", deleted)
    except Exception as err:
        logger.warning("Startup: password reset token cleanup skipped: %s", err)


def _mark_stuck_runs() -> None:
    """Mark runs stuck in 'running' for more than 10 minutes as failed.  Idempotent."""
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import update

    from app.database.connection import get_app_sessionmaker
    from app.models.app import QueryRun

    cutoff = datetime.now(UTC) - timedelta(minutes=10)
    Session = get_app_sessionmaker()
    with Session() as db:
        result = db.execute(
            update(QueryRun)
            .where(QueryRun.status == "running", QueryRun.created_at < cutoff)
            .values(
                status="failed",
                completed_at=datetime.now(UTC),
                saved_state=None,
                error={"title": "Query interrupted", "message": "Interrupted by a server restart."},
            )
        )
        db.commit()
    if result.rowcount:
        logger.info("Periodic cleanup: marked %d stuck run(s) as failed.", result.rowcount)


def _start_periodic_stuck_run_cleanup(stop: threading.Event, interval_seconds: int = 60) -> threading.Thread:
    """Return a started daemon thread that checks for stuck runs every `interval_seconds`."""

    def worker() -> None:
        while not stop.wait(timeout=interval_seconds):
            try:
                _mark_stuck_runs()
            except Exception as err:  # never crash the background thread
                logger.warning("Periodic stuck-run cleanup failed: %s", err)
            try:
                from app.services.password_reset_service import delete_expired_reset_tokens
                from app.database.connection import get_app_sessionmaker
                _Session = get_app_sessionmaker()
                with _Session() as db:
                    delete_expired_reset_tokens(db)
            except Exception as err:
                logger.warning("Periodic reset-token cleanup failed: %s", err)

    t = threading.Thread(target=worker, name="stuck-run-cleanup", daemon=True)
    t.start()
    return t


# ---------------------------------------------------------------------------
# App factory


def create_app() -> FastAPI:
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI):
        _cleanup_stale_runs()
        stop = threading.Event()
        _start_periodic_stuck_run_cleanup(stop)
        yield
        stop.set()

    is_production = settings.app_env == "production"

    app = FastAPI(
        title=settings.app_name,
        description="Secure agentic Text-to-SQL data analyst API.",
        version="0.1.0",
        debug=settings.debug,
        lifespan=lifespan,
        # Disable interactive docs in production to avoid exposing the full API schema.
        docs_url=None if is_production else "/docs",
        redoc_url=None if is_production else "/redoc",
        openapi_url=None if is_production else "/openapi.json",
    )

    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    @app.exception_handler(ServiceError)
    async def service_error_handler(request: Request, error: ServiceError) -> JSONResponse:
        return JSONResponse(status_code=error.status_code, content={"detail": error.message})

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
        return response

    @app.middleware("http")
    async def reject_foreign_origins(request: Request, call_next):
        """CSRF defence for cookie sessions: a browser always sends Origin on cross-site writes.

        SameSite=None cookies (production) are attached to requests from any site, so a state-changing
        request that names a different origin than the frontend is refused. Requests without an
        Origin header (curl, server-to-server) are not browser CSRF and pass.
        """
        origin = request.headers.get("origin")
        if request.method in UNSAFE_METHODS and origin and origin.rstrip("/") != settings.frontend_url.rstrip("/"):
            return JSONResponse(status_code=403, content={"detail": "Request origin not allowed."})
        return await call_next(request)

    # Added last so it is the outermost layer and also adds CORS headers to the error responses above.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_url],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/", tags=["meta"])
    def root() -> dict[str, str]:
        base: dict[str, str] = {"name": settings.app_name, "status": "running"}
        if not is_production:
            base["docs"] = "/docs"
        return base

    @app.get("/health", tags=["meta"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(auth.router)
    app.include_router(admin.router)
    app.include_router(query.router)
    app.include_router(approvals.router)
    app.include_router(audit.router)
    app.include_router(schema.router)

    return app


app = create_app()

