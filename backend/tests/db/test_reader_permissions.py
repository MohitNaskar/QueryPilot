"""The read-only role: what it can read, and everything it must not be able to do.

Grants are the real security boundary. The role's session defaults (read-only, 10s timeout) can be
overridden by the role itself, so several tests switch the session to read-write first and show that
the writes are still refused.
"""

from __future__ import annotations

import csv
import time

import psycopg
import pytest
from psycopg import errors

from app.database.provision import ANALYTICS_TABLES
from tests.db.conftest import connect


def csv_rows(csv_dir, table: str) -> int:
    with (csv_dir / f"{table}.csv").open(newline="", encoding="utf-8") as handle:
        return sum(1 for _ in csv.DictReader(handle))


def test_there_are_twelve_analytics_tables() -> None:
    assert len(ANALYTICS_TABLES) == 12


@pytest.mark.parametrize("table", ANALYTICS_TABLES)
def test_reader_can_select_every_table(reader: psycopg.Connection, csv_dir, table: str) -> None:
    count = reader.execute(f'SELECT count(*) FROM public."{table}"').fetchone()[0]
    assert count == csv_rows(csv_dir, table)


def test_reader_has_select_on_the_twelve_tables_only(reader: psycopg.Connection, owner: psycopg.Connection) -> None:
    tables = [r[0] for r in owner.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'").fetchall()]
    assert "alembic_version" in tables
    privileges = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")
    for table in tables:
        held = {
            p
            for p in privileges
            if owner.execute("SELECT has_table_privilege('querypilot_reader', %s, %s)", (f"public.{table}", p)).fetchone()[0]
        }
        assert held == ({"SELECT"} if table in ANALYTICS_TABLES else set()), table


def test_reader_cannot_read_alembic_version(reader: psycopg.Connection) -> None:
    with pytest.raises(errors.InsufficientPrivilege):
        reader.execute("SELECT * FROM alembic_version")


WRITE_STATEMENTS = {
    "insert": "INSERT INTO categories (name) VALUES ('Hacked')",
    "update": "UPDATE categories SET name = 'Hacked'",
    "delete": "DELETE FROM categories",
    "truncate": "TRUNCATE categories",
    "drop table": "DROP TABLE categories",
    "alter table": "ALTER TABLE categories ADD COLUMN evil text",
    "create table": "CREATE TABLE evil (id int)",
    "create temporary table": "CREATE TEMPORARY TABLE evil (id int)",
    "create temp table as": "CREATE TEMP TABLE evil AS SELECT 1",
    "create schema": "CREATE SCHEMA evil",
    "create view": "CREATE VIEW evil AS SELECT 1",
    "create function": "CREATE FUNCTION evil() RETURNS int LANGUAGE sql AS 'SELECT 1'",
}

SWITCH_TO_READ_WRITE = {
    "default session": [],
    "default_transaction_read_only off": ["SET default_transaction_read_only = off"],
    "session characteristics read write": ["SET SESSION CHARACTERISTICS AS TRANSACTION READ WRITE"],
}


@pytest.mark.parametrize("mode", SWITCH_TO_READ_WRITE)
@pytest.mark.parametrize("name", WRITE_STATEMENTS)
def test_reader_cannot_modify_anything(reader: psycopg.Connection, owner: psycopg.Connection, name: str, mode: str) -> None:
    for setup in SWITCH_TO_READ_WRITE[mode]:
        reader.execute(setup)  # the role may change its own settings; it must still not be able to write
    with pytest.raises((errors.InsufficientPrivilege, errors.ReadOnlySqlTransaction)):
        reader.execute(WRITE_STATEMENTS[name])
    # Nothing leaked through: the data is intact and no stray object exists.
    assert owner.execute("SELECT count(*) FROM categories").fetchone()[0] == 10
    assert owner.execute("SELECT to_regclass('public.evil'), to_regnamespace('evil')").fetchone() == (None, None)


def test_privilege_errors_not_just_read_only_errors(reader: psycopg.Connection) -> None:
    """After switching to read-write the refusal must come from missing privileges."""
    reader.execute("SET default_transaction_read_only = off")
    for statement in WRITE_STATEMENTS.values():
        with pytest.raises(errors.InsufficientPrivilege):
            reader.execute(statement)


def test_reader_cannot_grant_itself_more(reader: psycopg.Connection, owner: psycopg.Connection) -> None:
    reader.execute("SET default_transaction_read_only = off")
    # PostgreSQL only warns when a non-owner GRANT has no effect, so check the result instead.
    reader.execute("GRANT INSERT ON categories TO querypilot_reader")
    assert owner.execute("SELECT has_table_privilege('querypilot_reader', 'categories', 'INSERT')").fetchone()[0] is False


def test_control_owner_can_create_temporary_tables(owner: psycopg.Connection) -> None:
    """Shows the refusals above come from the reader's missing privileges, not a broken setup."""
    owner.execute("CREATE TEMPORARY TABLE control_check (id int)")
    owner.execute("DROP TABLE control_check")


def test_reader_cannot_connect_to_the_app_database(analytics_ready) -> None:
    s = analytics_ready
    with pytest.raises(psycopg.OperationalError, match="permission denied"):
        connect(s, s.analytics_reader_user, s.analytics_reader_password.get_secret_value(), s.app_db_name)


def test_reader_role_is_login_only(admin: psycopg.Connection, analytics_ready) -> None:
    row = admin.execute(
        """
        SELECT rolsuper, rolcreatedb, rolcreaterole, rolcanlogin, rolreplication, rolbypassrls, rolconfig
        FROM pg_roles WHERE rolname = %s
        """,
        (analytics_ready.analytics_reader_user,),
    ).fetchone()
    assert row[:6] == (False, False, False, True, False, False)
    assert "statement_timeout=10000ms" in row[6]
    assert "default_transaction_read_only=on" in row[6]
    memberships = admin.execute(
        """
        SELECT count(*) FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member WHERE r.rolname = %s
        """,
        (analytics_ready.analytics_reader_user,),
    ).fetchone()[0]
    assert memberships == 0


def test_public_has_no_database_or_schema_privileges(owner: psycopg.Connection, admin: psycopg.Connection, analytics_ready) -> None:
    for database in (analytics_ready.analytics_db_name, analytics_ready.app_db_name):
        granted = admin.execute(
            "SELECT count(*) FROM pg_database d, aclexplode(d.datacl) a WHERE d.datname = %s AND a.grantee = 0",
            (database,),
        ).fetchone()[0]
        assert granted == 0, f"PUBLIC still has privileges on {database}"
    public_on_schema = owner.execute(
        "SELECT count(*) FROM pg_namespace n, aclexplode(n.nspacl) a WHERE n.nspname = 'public' AND a.grantee = 0"
    ).fetchone()[0]
    assert public_on_schema == 0
    reader_on_schema = owner.execute(
        "SELECT has_schema_privilege('querypilot_reader', 'public', 'USAGE'), "
        "has_schema_privilege('querypilot_reader', 'public', 'CREATE')"
    ).fetchone()
    assert reader_on_schema == (True, False)
    assert owner.execute("SELECT has_database_privilege('querypilot_reader', current_database(), 'TEMPORARY')").fetchone()[0] is False


def test_reader_session_defaults(reader: psycopg.Connection) -> None:
    assert reader.execute("SHOW default_transaction_read_only").fetchone()[0] == "on"
    assert reader.execute("SHOW statement_timeout").fetchone()[0] == "10s"
    assert reader.execute("SHOW timezone").fetchone()[0] == "UTC"


def test_slow_query_times_out(reader: psycopg.Connection) -> None:
    started = time.monotonic()
    with pytest.raises(errors.QueryCanceled, match="statement timeout"):
        reader.execute("SELECT pg_sleep(30)")
    assert 9 <= time.monotonic() - started < 15


def test_app_reader_engine_applies_per_connection_settings(analytics_ready) -> None:
    from sqlalchemy import text

    from app.database.connection import get_analytics_reader_engine

    with get_analytics_reader_engine().connect() as connection:
        assert connection.execute(text("SHOW default_transaction_read_only")).scalar_one() == "on"
        assert connection.execute(text("SHOW statement_timeout")).scalar_one() == "10s"
        assert connection.execute(text("SELECT count(*) FROM customers")).scalar_one() == 2000
