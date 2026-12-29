from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import URL, Engine, NullPool, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings


def _is_pooler_host(url: URL) -> bool:
    """True when the URL points to a PgBouncer pooler (e.g. Neon's -pooler hostname).

    PgBouncer in transaction mode rejects libpq startup parameters (the ``options`` keyword).
    For pooler connections all safety guards are applied inside each transaction instead.
    """
    return "-pooler" in str(url.host or "")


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

    For direct connections, session-level defaults are set at connect time (defence in depth: the
    role can override them, so the real boundary is its grants).  For pooler connections (hostname
    contains '-pooler'), PgBouncer transaction mode rejects startup parameters, so connect_args is
    left empty.  In both cases all safety guards — read-only, timeout, UTC — are enforced inside
    each transaction by the execute node.

    NullPool avoids any risk of a stale connection carrying session-level settings across requests.
    """
    url = settings.analytics_reader_url
    if _is_pooler_host(url):
        connect_args: dict = {}
    else:
        options = (
            f"-c timezone=UTC -c default_transaction_read_only=on "
            f"-c statement_timeout={settings.analytics_statement_timeout_ms}"
        )
        connect_args = {"options": options}
    return create_engine(
        url,
        poolclass=NullPool,
        connect_args=connect_args,
    )
