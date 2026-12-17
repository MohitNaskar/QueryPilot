from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

# Engine creation is lazy: no connection is opened until first use.
engine = create_engine(settings.database_url.get_secret_value(), pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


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


def get_session() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session
