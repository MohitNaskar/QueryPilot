"""Builds the schema description that is given to the language model.

Nothing is imported from backend/. The caller passes in the SQLAlchemy metadata of the company tables
and the policy values (allowed tables, sensitive columns, row estimates) in a SchemaInfo.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta

import sqlalchemy as sa
from sqlalchemy import MetaData

MONTH = {1: "Jan", 2: "Feb", 3: "Mar", 4: "Apr", 5: "May", 6: "Jun", 7: "Jul", 8: "Aug", 9: "Sep", 10: "Oct", 11: "Nov", 12: "Dec"}


@dataclass(frozen=True)
class SchemaInfo:
    """Everything the schema description is built from."""

    metadata: MetaData  # the company tables (backend: AnalyticsBase.metadata)
    allowed_tables: Iterable[str]  # backend: policy.ALLOWED_TABLES
    sensitive_columns: Iterable[tuple[str, str]]  # backend: policy.SENSITIVE_COLUMNS
    row_estimates: Mapping[str, int] = field(default_factory=dict)  # backend: policy.TABLE_ROW_ESTIMATES
    max_rows: int = 1000  # backend: policy.MAX_ROWS


def quarter_bounds(today: date, quarters_back: int) -> tuple[str, date, date]:
    """(label, first day, last day) of the quarter `quarters_back` quarters before the current one."""
    index = today.year * 4 + (today.month - 1) // 3 - quarters_back
    year, quarter = divmod(index, 4)
    quarter += 1
    start = date(year, 3 * (quarter - 1) + 1, 1)
    next_start = date(year + (quarter == 4), 1 if quarter == 4 else 3 * quarter + 1, 1)
    end = next_start - timedelta(days=1)
    label = f"Q{quarter} {year} ({MONTH[start.month]} {start.day} – {MONTH[end.month]} {end.day} {year})"
    return label, start, end


def _type_name(column: sa.Column) -> str:
    kind = column.type
    if isinstance(kind, sa.Numeric):
        return f"numeric({kind.precision},{kind.scale})" if kind.precision else "numeric"
    if isinstance(kind, sa.Integer):
        return "integer"
    if isinstance(kind, sa.DateTime):
        return "timestamptz" if kind.timezone else "timestamp"
    if isinstance(kind, sa.Date):
        return "date"
    return "text"


def _allowed_values(table: sa.Table) -> list[str]:
    """Column value lists, read from CHECK constraints like ``status IN ('a', 'b')``."""
    lines = []
    for constraint in table.constraints:
        if not isinstance(constraint, sa.CheckConstraint):
            continue
        match = re.fullmatch(r"\s*(\w+)\s+IN\s*\((.*)\)\s*", str(constraint.sqltext), re.S)
        if match:
            values = [v.strip().strip("'") for v in match.group(2).split(",")]
            lines.append(f"  {table.name}.{match.group(1)}: {', '.join(values)}")
    return lines


def build_schema_context(info: SchemaInfo, today: date | None = None) -> str:
    today = today or date.today()
    allowed = set(info.allowed_tables)
    sensitive = set(info.sensitive_columns)
    tables = [t for t in info.metadata.sorted_tables if t.name in allowed]

    out: list[str] = ["DATABASE: shop_analytics (PostgreSQL 16)", "", "TABLES", "------"]
    for table in tables:
        estimate = info.row_estimates.get(table.name)
        out.append(f"{table.name} (≈{estimate:,} rows)" if estimate else table.name)
        width = max(len(c.name) for c in table.columns)
        for column in table.columns:
            marks = []
            if column.primary_key:
                marks.append("PK")
            if (table.name, column.name) in sensitive:
                marks.append("⚠ SENSITIVE")
            out.append(f"  {column.name.ljust(width)}  {_type_name(column).ljust(14)}{' '.join(marks)}".rstrip())
        out.append("")

    out += ["RELATIONSHIPS", "-------------"]
    for table in tables:
        for column in table.columns:
            for fk in column.foreign_keys:
                target = fk.column
                if target.table.name in allowed:
                    note = "  (nullable)" if column.nullable else ""
                    out.append(f"{table.name}.{column.name} → {target.table.name}.{target.name}{note}")
    out.append("")

    values = [line for table in tables for line in _allowed_values(table)]
    if values:
        out += ["ALLOWED VALUES", "--------------", *values, ""]

    last, last_start, last_end = quarter_bounds(today, 1)
    before, _, _ = quarter_bounds(today, 2)
    out += [
        "BUSINESS DEFINITIONS",
        "--------------------",
        "Net revenue: (quantity × unit_price) − discount − refunds, for orders with status = 'delivered',",
        "  using orders.order_date. Refunds are returns.refund_amount, joined through order_items.",
        "Discount is an amount (not a percentage) taken off the whole line.",
        "Late delivery: shipments.delivered_at > shipments.promised_at.",
        "Return rate: units returned (returns.quantity) / units sold (order_items.quantity).",
        f"Last quarter: {last}",
        f"  computed from today's date at build time (use order_date >= '{last_start}' AND order_date < '{last_end + timedelta(days=1)}').",
        f"The quarter before last quarter: {before}",
        f"Current date: {today}",
        "",
        "NOTES",
        "-----",
        "- ⚠ SENSITIVE columns require human approval before the query runs.",
        "- Only the tables listed above are accessible. No system tables.",
        f"- Do not add a LIMIT clause; it is added automatically (max {info.max_rows:,} rows).",
        "- All timestamps are UTC. Use half-open ranges (>= start AND < next day) for date filters.",
    ]
    return "\n".join(out)
