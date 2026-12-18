from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.api.rate_limit import limiter
from app.api.routes import admin, approvals, audit, auth, query, schema
from app.core.config import settings
from app.services.user_service import ServiceError

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _cleanup_stale_runs() -> None:
    """Mark any runs stuck in 'running' as failed — they were interrupted by a server restart."""
    import logging
    from datetime import UTC, datetime

    from sqlalchemy import update

    from app.database.connection import get_app_sessionmaker
    from app.models.app import QueryRun

    logger = logging.getLogger(__name__)
    Session = get_app_sessionmaker()
    with Session() as db:
        result = db.execute(
            update(QueryRun)
            .where(QueryRun.status == "running")
            .values(
                status="failed",
                completed_at=datetime.now(UTC),
                saved_state=None,
                error={"title": "Server restarted", "message": "The server restarted while this query was running."},
            )
        )
        db.commit()
    logger.info("Startup: cleaned up %d stale running run(s).", result.rowcount)


def create_app() -> FastAPI:
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI):
        _cleanup_stale_runs()
        yield

    app = FastAPI(
        title=settings.app_name,
        description="Secure agentic Text-to-SQL data analyst API.",
        version="0.1.0",
        debug=settings.debug,
        lifespan=lifespan,
    )

    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    @app.exception_handler(ServiceError)
    async def service_error_handler(request: Request, error: ServiceError) -> JSONResponse:
        return JSONResponse(status_code=error.status_code, content={"detail": error.message})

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
        return {"name": settings.app_name, "status": "running", "docs": "/docs"}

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
