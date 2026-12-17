"""The policy must not drift from the real database models and data (no database needed)."""

from __future__ import annotations

import csv

import pytest

from app.database.base import AnalyticsBase
from app.models import analytics as _analytics  # noqa: F401  (registers the tables)
from app.security import policy
from tests.db.conftest import DATA_DIR

MODEL_TABLES = AnalyticsBase.metadata.tables


def test_allowed_tables_are_exactly_the_twelve_company_tables() -> None:
    assert policy.ALLOWED_TABLES == frozenset(MODEL_TABLES)
    assert len(policy.ALLOWED_TABLES) == 12


def test_application_tables_are_not_allowed() -> None:
    for name in ("users", "refresh_tokens", "audit_logs", "alembic_version"):
        assert name not in policy.ALLOWED_TABLES


def test_every_sensitive_column_exists() -> None:
    for table, column in policy.SENSITIVE_COLUMNS:
        assert table in MODEL_TABLES and column in MODEL_TABLES[table].columns, (table, column)
    assert set(policy.SENSITIVE_BY_TABLE) == {t for t, _ in policy.SENSITIVE_COLUMNS}


def test_row_estimates_cover_every_table_and_are_close_to_the_data() -> None:
    assert set(policy.TABLE_ROW_ESTIMATES) == set(policy.ALLOWED_TABLES)
    csv_dir = DATA_DIR / "csv"
    if not csv_dir.exists():
        pytest.skip("sample CSVs not generated")
    for table, estimate in policy.TABLE_ROW_ESTIMATES.items():
        with (csv_dir / f"{table}.csv").open(newline="", encoding="utf-8") as handle:
            actual = sum(1 for _ in csv.DictReader(handle))
        assert abs(actual - estimate) <= 0.1 * actual, f"{table}: estimate {estimate}, actual {actual}"


def test_function_deny_list_is_lower_case_and_prefixes_cover_the_pg_family() -> None:
    assert all(name == name.lower() for name in policy.DANGEROUS_FUNCTIONS)
    for name in ("pg_sleep", "pg_read_file", "lo_import", "inet_client_addr", "set_config"):
        assert name in policy.DANGEROUS_FUNCTIONS
    assert policy.MAX_ROWS == 1000
    assert policy.ALLOWED_SCHEMAS == frozenset({"public"})
    assert policy.FORBIDDEN_SCHEMAS >= {"pg_catalog", "information_schema"}
