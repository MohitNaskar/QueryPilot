"""Cost heuristics for validated queries.

These are approximations read from the query's syntax tree, not PostgreSQL's EXPLAIN output. They only
decide whether a query is likely to be expensive enough to need a reviewer's approval, and what to show
that reviewer.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from sqlglot import exp

from app.security.policy import DEFAULT_TABLE_ROWS, MAX_ESTIMATED_ROWS, TABLE_ROW_ESTIMATES

ROWS_PER_SECOND = 100_000  # a rough guess, for display only


@dataclass(frozen=True)
class CostEstimate:
    rows_scanned: int
    plan_cost: float  # arbitrary units, for display only
    estimated_seconds: float


def count_joins(statement: exp.Expression) -> int:
    return sum(1 for _ in statement.find_all(exp.Join))


def is_cross_join(join: exp.Join) -> bool:
    """A join with no condition: CROSS JOIN, a comma join (FROM a, b), or ON TRUE / ON 1 = 1."""
    if isinstance(join.this, exp.Lateral) or join.find(exp.Lateral):
        return False  # a LATERAL join is correlated with the rows to its left
    if join.args.get("kind") == "CROSS":
        return True
    on = join.args.get("on")
    if join.args.get("using") or join.args.get("method") == "NATURAL":
        return False
    if on is None:
        # A comma join. Joins to a table function such as unnest() are correlated, not Cartesian.
        return isinstance(join.this, (exp.Table, exp.Subquery, exp.Alias))
    if isinstance(on, exp.Boolean):
        return bool(on.this)
    if isinstance(on, exp.EQ) and isinstance(on.left, exp.Literal) and isinstance(on.right, exp.Literal):
        return on.left.this == on.right.this
    return False


def _real_table_name(table: exp.Table) -> str:
    return table.name.lower() if not getattr(table.this, "quoted", False) else table.name


def _aliases(statement: exp.Expression, referenced_tables: set[str]) -> dict[str, set[str]]:
    """alias (or table name) -> real table names, for the tables this query reads."""
    aliases: dict[str, set[str]] = defaultdict(set)
    for table in statement.find_all(exp.Table):
        name = _real_table_name(table)
        if name in referenced_tables:
            aliases[name].add(name)
            if table.alias:
                aliases[table.alias.lower()].add(name)
    return aliases


def _filtered_tables(statement: exp.Expression, referenced_tables: set[str]) -> set[str]:
    """Tables a WHERE clause narrows. A column with no table qualifier cannot be attributed to one
    table, so it counts as narrowing all of them (this keeps the heuristic from over-flagging)."""
    aliases = _aliases(statement, referenced_tables)
    filtered: set[str] = set()
    for where in statement.find_all(exp.Where):
        for column in where.find_all(exp.Column):
            qualifier = column.table.lower()
            if qualifier:
                filtered |= aliases.get(qualifier, set())
            else:
                filtered |= referenced_tables
    return filtered


def estimate_cost(statement: exp.Expression, referenced_tables: set[str]) -> CostEstimate:
    base = sum(TABLE_ROW_ESTIMATES.get(table, DEFAULT_TABLE_ROWS) for table in referenced_tables)
    join_count = count_joins(statement)
    cross_join = any(is_cross_join(join) for join in statement.find_all(exp.Join))
    possible_full_scans = referenced_tables - _filtered_tables(statement, referenced_tables)

    if cross_join:
        rows_scanned = base**2  # Cartesian product: worst case
    elif possible_full_scans:
        rows_scanned = base * max(join_count, 1)
    else:
        rows_scanned = base
    rows_scanned = min(rows_scanned, MAX_ESTIMATED_ROWS)

    return CostEstimate(
        rows_scanned=rows_scanned,
        plan_cost=rows_scanned / 1_000,
        estimated_seconds=max(rows_scanned / ROWS_PER_SECOND, 0.0),
    )
