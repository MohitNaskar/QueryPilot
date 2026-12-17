"""Idempotent provisioning of roles, databases and privileges.

    python -m app.database.provision          (from backend/, virtual environment active)

Run it as the PostgreSQL admin (POSTGRES_USER). It is safe to run again, on a new or an existing
volume: it creates what is missing and re-applies every setting and privilege. It never drops data.
Passwords come from the settings and are never printed.

Order: provision, then ``alembic upgrade head`` (creates the tables), then provision again only if
you need to repair grants (the migration also grants SELECT to the reader).
"""

from __future__ import annotations

import sys

import psycopg
from psycopg import sql

from app.core.config import Settings, get_settings
from app.database.base import AnalyticsBase
from app.models import analytics as _analytics  # noqa: F401  (registers the tables)

ANALYTICS_TABLES: tuple[str, ...] = tuple(t.name for t in AnalyticsBase.metadata.sorted_tables)

ROLE_ATTRIBUTES = "LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS INHERIT"
READER_CONNECTION_LIMIT = 20


def _connect(settings: Settings, database: str) -> psycopg.Connection:
    url = settings.admin_url(database)
    connection = psycopg.connect(
        host=url.host,
        port=url.port,
        user=url.username,
        password=url.password,
        dbname=database,
        autocommit=True,
    )
    # Keep passwords out of the server log, even if a statement fails.
    connection.execute("SET log_statement = 'none'")
    connection.execute("SET log_min_error_statement = 'panic'")
    return connection


def _role_exists(cur: psycopg.Cursor, name: str) -> bool:
    return cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (name,)).fetchone() is not None


def _ensure_role(cur: psycopg.Cursor, name: str, password: str, extra: str = "") -> None:
    verb = "ALTER" if _role_exists(cur, name) else "CREATE"
    cur.execute(
        sql.SQL("{verb} ROLE {role} {attributes} {extra} PASSWORD {password}").format(
            verb=sql.SQL(verb),
            role=sql.Identifier(name),
            attributes=sql.SQL(ROLE_ATTRIBUTES),
            extra=sql.SQL(extra),
            password=sql.Literal(password),
        )
    )
    # A role with memberships could inherit privileges (for example pg_read_all_data).
    memberships = cur.execute(
        """
        SELECT granted.rolname FROM pg_auth_members m
        JOIN pg_roles granted ON granted.oid = m.roleid
        JOIN pg_roles member ON member.oid = m.member
        WHERE member.rolname = %s
        """,
        (name,),
    ).fetchall()
    for (granted,) in memberships:
        cur.execute(sql.SQL("REVOKE {granted} FROM {role}").format(granted=sql.Identifier(granted), role=sql.Identifier(name)))


def _ensure_database(cur: psycopg.Cursor, name: str, owner: str) -> None:
    exists = cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone()
    if not exists:
        cur.execute(sql.SQL("CREATE DATABASE {db} OWNER {owner} ENCODING 'UTF8'").format(db=sql.Identifier(name), owner=sql.Identifier(owner)))
    cur.execute(sql.SQL("ALTER DATABASE {db} OWNER TO {owner}").format(db=sql.Identifier(name), owner=sql.Identifier(owner)))
    # PUBLIC gets CONNECT and TEMPORARY by default; take both away.
    cur.execute(sql.SQL("REVOKE ALL ON DATABASE {db} FROM PUBLIC").format(db=sql.Identifier(name)))


def _provision_roles_and_databases(settings: Settings, cur: psycopg.Cursor) -> None:
    owner, reader = settings.analytics_owner_user, settings.analytics_reader_user
    analytics, app = settings.analytics_db_name, settings.app_db_name

    _ensure_role(cur, owner, settings.analytics_owner_password.get_secret_value())
    _ensure_role(
        cur,
        reader,
        settings.analytics_reader_password.get_secret_value(),
        extra=f"CONNECTION LIMIT {READER_CONNECTION_LIMIT}",
    )
    # Defaults for the reader. The role can override them, so the grants are the real boundary.
    cur.execute(sql.SQL("ALTER ROLE {r} SET statement_timeout = {v}").format(r=sql.Identifier(reader), v=sql.Literal(f"{settings.analytics_statement_timeout_ms}ms")))
    cur.execute(sql.SQL("ALTER ROLE {r} SET default_transaction_read_only = on").format(r=sql.Identifier(reader)))

    _ensure_database(cur, analytics, owner)
    _ensure_database(cur, app, owner)
    cur.execute(sql.SQL("ALTER DATABASE {db} SET timezone = 'UTC'").format(db=sql.Identifier(analytics)))

    cur.execute(sql.SQL("GRANT CONNECT ON DATABASE {db} TO {r}").format(db=sql.Identifier(analytics), r=sql.Identifier(reader)))
    cur.execute(sql.SQL("REVOKE ALL ON DATABASE {db} FROM {r}").format(db=sql.Identifier(app), r=sql.Identifier(reader)))
    # TEMPORARY (temp tables) stays revoked for the reader: only CONNECT was granted above.


def _harden_schema(settings: Settings, database: str, reader_usage: bool) -> None:
    owner, reader = settings.analytics_owner_user, settings.analytics_reader_user
    with _connect(settings, database) as connection:
        cur = connection.cursor()
        cur.execute(sql.SQL("ALTER SCHEMA public OWNER TO {o}").format(o=sql.Identifier(owner)))
        cur.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")
        cur.execute(sql.SQL("REVOKE ALL ON SCHEMA public FROM {r}").format(r=sql.Identifier(reader)))
        if reader_usage:
            cur.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {r}").format(r=sql.Identifier(reader)))


def grant_reader_select(settings: Settings) -> list[str]:
    """Give the reader SELECT on exactly the analytics tables that exist; return those tables."""
    reader = settings.analytics_reader_user
    granted: list[str] = []
    with _connect(settings, settings.analytics_db_name) as connection:
        cur = connection.cursor()
        cur.execute("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC")
        cur.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {r}").format(r=sql.Identifier(reader)))
        cur.execute(sql.SQL("REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {r}").format(r=sql.Identifier(reader)))
        for table in ANALYTICS_TABLES:
            if cur.execute("SELECT to_regclass(%s)", (f"public.{table}",)).fetchone()[0] is None:
                continue
            cur.execute(sql.SQL("GRANT SELECT ON TABLE public.{t} TO {r}").format(t=sql.Identifier(table), r=sql.Identifier(reader)))
            granted.append(table)
    return granted


def provision(settings: Settings | None = None) -> list[str]:
    settings = settings or get_settings()
    with _connect(settings, "postgres") as connection:
        _provision_roles_and_databases(settings, connection.cursor())
    _harden_schema(settings, settings.analytics_db_name, reader_usage=True)
    _harden_schema(settings, settings.app_db_name, reader_usage=False)
    return grant_reader_select(settings)


def main() -> int:
    settings = get_settings()
    try:
        granted = provision(settings)
    except (psycopg.OperationalError, RuntimeError) as error:
        print(f"Provisioning failed: {error}", file=sys.stderr)
        return 1
    print(f"Roles ready: {settings.analytics_owner_user} (owner), {settings.analytics_reader_user} (read-only)")
    print(f"Databases ready: {settings.analytics_db_name}, {settings.app_db_name}")
    if granted:
        print(f"SELECT granted to the reader on {len(granted)} table(s).")
    else:
        print("No analytics tables yet. Run `alembic upgrade head`; the migration grants SELECT to the reader.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
