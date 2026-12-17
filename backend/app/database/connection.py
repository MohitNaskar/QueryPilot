from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings


@lru_cache
def get_app_engine() -> Engine:
    """Owner role on the querypilot database (users, refresh tokens, audit log).

    Engine creation is lazy: nothing connects, and no credentials are needed, until first use.
    """
    return create_engine(
        settings.app_database_url,
        pool_pre_ping=True,
        connect_args={"options": "-c timezone=UTC"},
    )


@lru_cache
def get_app_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_app_engine(), autoflush=False, expire_on_commit=False)


def get_app_session() -> Iterator[Session]:
    """FastAPI dependency. Routes commit explicitly; anything uncommitted is rolled back on close."""
    with get_app_sessionmaker()() as session:
        yield session


@lru_cache
def get_analytics_owner_engine() -> Engine:
    """Owner of shop_analytics: migrations and data loading only, never generated SQL."""
    return create_engine(
        settings.analytics_owner_url,
        pool_pre_ping=True,
        connect_args={"options": "-c timezone=UTC"},
    )


@lru_cache
def get_analytics_reader_engine() -> Engine:
    """SELECT-only role for validated, generated SQL.

    The session settings below are defence in depth. The role can change them itself, so the real
    boundary is its grants. Callers must also set them per query, and the SQL validator must reject
    SET / RESET statements.
    """
    options = (
        f"-c timezone=UTC -c default_transaction_read_only=on "
        f"-c statement_timeout={settings.analytics_statement_timeout_ms}"
    )
    return create_engine(
        settings.analytics_reader_url,
        pool_pre_ping=True,
        connect_args={"options": options},
    )
