"""Load the sample CSV files into shop_analytics.

    python -m app.database.loader                                  (from backend/)
    python -m app.database.loader --reset --confirm shop_analytics (development only)

Properties:
- One transaction for all 12 tables, in foreign-key order. Any failure rolls everything back, so the
  database is left exactly as it was.
- Idempotent: rows are upserted by id (unchanged rows are not rewritten), so running it twice never
  duplicates anything. After loading, every table must hold exactly the rows of its CSV.
- Id sequences are reset to the highest loaded id.
- ``--reset`` empties the 12 tables first. It refuses to run unless APP_ENV is "development", the
  database server is local and the database name is typed as confirmation.

The loader connects as the owner role, never as the read-only reader.
"""

from __future__ import annotations

import argparse
import csv
import sys
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from sqlalchemy import Engine, Table
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.config import BACKEND_DIR, Settings, get_settings
from app.database.base import AnalyticsBase
from app.models import analytics as _analytics  # noqa: F401  (registers the tables)

DEFAULT_CSV_DIR = BACKEND_DIR / "data" / "csv"
TS_FORMAT = "%Y-%m-%d %H:%M:%S"
BATCH_SIZE = 5000
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class LoadError(Exception):
    """The CSV files or the database state do not allow a safe load."""


def _convert(column: sa.Column, raw: str) -> Any:
    if raw == "":
        if column.nullable:
            return None
        if isinstance(column.type, sa.Text):
            return ""
        raise LoadError(f"{column.table.name}.{column.name}: empty value in a NOT NULL column")
    kind = column.type
    if isinstance(kind, sa.Integer):
        return int(raw)
    if isinstance(kind, sa.Numeric):
        return Decimal(raw)
    if isinstance(kind, sa.DateTime):
        # The CSV times carry no zone; they are defined as UTC.
        return datetime.strptime(raw, TS_FORMAT).replace(tzinfo=UTC)
    if isinstance(kind, sa.Date):
        return date.fromisoformat(raw)
    return raw


def read_csv_rows(table: Table, csv_dir: Path) -> list[dict[str, Any]]:
    path = csv_dir / f"{table.name}.csv"
    if not path.exists():
        raise LoadError(f"Missing {path}. Run backend/data/generate_data.py first.")
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        expected = [column.name for column in table.columns]
        if reader.fieldnames != expected:
            raise LoadError(f"{path.name}: columns {reader.fieldnames} do not match the table {expected}")
        try:
            return [{column.name: _convert(column, row[column.name]) for column in table.columns} for row in reader]
        except (ValueError, ArithmeticError) as error:
            raise LoadError(f"{path.name}: {error}") from error


def check_reset_allowed(settings: Settings, confirm: str | None) -> None:
    if settings.app_env != "development":
        raise LoadError(f"Refusing to reset: APP_ENV is {settings.app_env!r}, not 'development'.")
    if settings.postgres_host not in LOCAL_HOSTS:
        raise LoadError(f"Refusing to reset: database host {settings.postgres_host!r} is not local.")
    if confirm != settings.analytics_db_name:
        raise LoadError(
            f"Reset deletes all data in {settings.analytics_db_name!r}. "
            f"Confirm by passing --confirm {settings.analytics_db_name}."
        )


def load(
    engine: Engine,
    csv_dir: Path = DEFAULT_CSV_DIR,
    reset: bool = False,
    settings: Settings | None = None,
    confirm: str | None = None,
) -> dict[str, int]:
    """Load every CSV in one transaction and return the row count per table."""
    if reset:
        check_reset_allowed(settings or get_settings(), confirm)

    tables = AnalyticsBase.metadata.sorted_tables  # parents before children
    data = {table.name: read_csv_rows(table, csv_dir) for table in tables}  # parse first; DB untouched on error

    counts: dict[str, int] = {}
    with engine.begin() as connection:
        if reset:
            names = ", ".join(f'"{table.name}"' for table in tables)
            connection.execute(sa.text(f"TRUNCATE TABLE {names} RESTART IDENTITY"))

        for table in tables:
            rows = data[table.name]
            columns = [column.name for column in table.columns if column.name != "id"]
            for start in range(0, len(rows), BATCH_SIZE):
                statement = pg_insert(table)
                excluded = statement.excluded
                statement = statement.on_conflict_do_update(
                    index_elements=["id"],
                    set_={name: excluded[name] for name in columns},
                    where=sa.tuple_(*[table.c[name] for name in columns]).is_distinct_from(
                        sa.tuple_(*[excluded[name] for name in columns])
                    ),
                )
                connection.execute(statement, rows[start : start + BATCH_SIZE])

            stored = connection.execute(sa.select(sa.func.count()).select_from(table)).scalar_one()
            if stored != len(rows):
                raise LoadError(
                    f"{table.name}: the database has {stored} rows but the CSV has {len(rows)}. "
                    "Use --reset (development only) to replace the data."
                )
            counts[table.name] = stored

        for table in tables:
            connection.execute(
                sa.text(
                    "SELECT setval(pg_get_serial_sequence(:table, 'id'), "
                    f'COALESCE((SELECT MAX(id) FROM "{table.name}"), 1), '
                    f'(SELECT MAX(id) FROM "{table.name}") IS NOT NULL)'
                ),
                {"table": f'public."{table.name}"'},
            )
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load the sample CSV files into shop_analytics.")
    parser.add_argument("--csv-dir", type=Path, default=DEFAULT_CSV_DIR)
    parser.add_argument("--reset", action="store_true", help="delete all rows first (development only)")
    parser.add_argument("--confirm", help="the database name, required with --reset")
    args = parser.parse_args(argv)

    from app.database.connection import get_analytics_owner_engine

    settings = get_settings()
    try:
        counts = load(get_analytics_owner_engine(), args.csv_dir, args.reset, settings, args.confirm)
    except LoadError as error:
        print(f"Load failed, nothing was changed: {error}", file=sys.stderr)
        return 1
    except sa.exc.SQLAlchemyError as error:
        reason = str(getattr(error, "orig", error)).splitlines()[0]
        print(f"Load failed and was rolled back: {reason}", file=sys.stderr)
        return 1
    for name, count in counts.items():
        print(f"{name:<12} {count:>7,} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
