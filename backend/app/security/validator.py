"""validate(sql) -> ValidationResult: the only gate between candidate SQL and the database.

A pure function: no database, no network, no side effects. The executor must refuse to run SQL that did
not come back from validate() with valid=True, and it must run ``result.sql`` (the rewritten query), never
the text it was given.

The checks run in the order of the numbered steps below. A failure in steps 1-10 returns immediately;
steps 11-13 never reject (except for an unreadable LIMIT), they set flags and rewrite the query.

Design rules:
- Fail closed. Anything unexpected, including an exception inside the validator, means "invalid".
- Allow-lists, not deny-lists, wherever possible (tables, schemas). Functions are the exception: they are
  denied by name and by prefix (see policy.py).
- The rewritten SQL is parsed and checked again before it is returned, so a quirk in SQL serialisation
  cannot turn an approved query into a different one.
- This is one of two independent layers. The querypilot_reader database role cannot write or read other
  tables whatever this function decides; this function adds early, explainable rejections, the row limit
  and the approval flags.
"""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.scope import Scope, traverse_scope

from app.security.cost import CostEstimate, count_joins, estimate_cost
from app.security.policy import (
    ALLOWED_SCHEMAS,
    ALLOWED_TABLES,
    APPROVAL_ROW_SCAN_THRESHOLD,
    DANGEROUS_FUNCTION_PREFIXES,
    DANGEROUS_FUNCTIONS,
    FORBIDDEN_SCHEMAS,
    MAX_JOINS_BEFORE_APPROVAL,
    MAX_ROWS,
    MAX_SQL_LENGTH,
    SENSITIVE_BY_TABLE,
    SENSITIVE_COLUMNS,
)

logger = logging.getLogger(__name__)

DIALECT = "postgres"

__all__ = ["CostEstimate", "ValidationResult", "validate"]


@dataclass
class ValidationResult:
    valid: bool
    sql: str | None  # rewritten SQL (LIMIT enforced) if valid; None if invalid
    errors: list[str] = field(default_factory=list)  # rejection reasons; empty when valid
    warnings: list[str] = field(default_factory=list)  # non-blocking notes
    sensitive_columns: list[str] = field(default_factory=list)  # e.g. ["customers.email"]
    needs_approval: bool = False  # sensitive columns, or a high estimated cost
    cost_estimate: CostEstimate | None = None


def _reject(error: str) -> ValidationResult:
    return ValidationResult(valid=False, sql=None, errors=[error])


def _types(*names: str) -> tuple[type[exp.Expression], ...]:
    """Expression classes by name, skipping any this sqlglot version does not have."""
    return tuple(getattr(exp, name) for name in names if hasattr(exp, name))


# Statements that change data or structure. Inside a SELECT they can only be a data-modifying CTE.
DATA_CHANGING = _types("Insert", "Update", "Delete", "Merge", "Create", "Drop", "Alter", "TruncateTable", "Grant", "Revoke")
# Statements that control the session or the server rather than read data.
SESSION_CONTROL = _types(
    "Command", "Transaction", "Commit", "Rollback", "SavePoint", "Set", "Copy", "Declare", "Pragma", "Use",
    "Analyze", "Show", "Describe", "Kill", "LoadData",
)  # fmt: skip


def _fold(node: exp.Expression | None) -> str:
    """PostgreSQL name folding: unquoted names are lower-cased, quoted names are kept exactly."""
    if node is None:
        return ""
    name = node.name
    return name if getattr(node, "quoted", False) else name.lower()


# ---------------------------------------------------------------------------
# Steps 3-10: blocking checks. Each returns an error message, or None.
# ---------------------------------------------------------------------------


def _not_select_error(statement: exp.Expression) -> str:
    kind = type(statement).__name__
    if isinstance(statement, exp.Command):
        word = str(statement.this).upper()
        if word == "EXPLAIN":
            return "Use the /query/validate endpoint to inspect queries. EXPLAIN is not allowed."
        return "Session control statements are not allowed."
    if isinstance(statement, exp.Copy):
        return "COPY is not allowed."
    if isinstance(statement, SESSION_CONTROL):
        return "Session control statements are not allowed."
    return f"Only SELECT statements are allowed. Got: {kind}."


def _check_select_only(statement: exp.Expression) -> str | None:
    # A set operation (UNION, INTERSECT, EXCEPT) is a read as long as every branch passes the checks below.
    if isinstance(statement, (exp.Select, exp.SetOperation)):
        return None
    return _not_select_error(statement)


def _check_no_into(statement: exp.Expression) -> str | None:
    return "SELECT INTO is not allowed." if statement.find(exp.Into) is not None else None


def _check_no_writable_cte(statement: exp.Expression) -> str | None:
    for with_clause in statement.find_all(exp.With):
        if with_clause.args.get("recursive"):
            return "Recursive CTEs are not allowed."
    if statement.find(*DATA_CHANGING) is not None:
        return "Data-modifying CTEs are not allowed."
    return None


def _check_no_session_control(statement: exp.Expression) -> str | None:
    if statement.find(*SESSION_CONTROL) is not None:
        return "Session control statements are not allowed."
    return None


def _function_name(node: exp.Func) -> str:
    return (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).lower()


def _check_no_dangerous_functions(statement: exp.Expression) -> str | None:
    for node in statement.find_all(exp.Func):
        name = _function_name(node)
        if name in DANGEROUS_FUNCTIONS or name.startswith(DANGEROUS_FUNCTION_PREFIXES):
            return f"Function '{name}' is not allowed."
    return None


def _check_no_locks(statement: exp.Expression) -> str | None:
    if statement.find(exp.Lock) is not None:
        return "FOR UPDATE and FOR SHARE are not allowed."
    return None


@dataclass
class _Analysis:
    real_tables: list[exp.Table]  # the tables the query reads (CTE references excluded)
    scope_by_select: dict[int, Scope]  # id(select node) -> its scope


def _cte_reference_ids(scopes: list[Scope]) -> set[int]:
    """ids of the Table nodes that refer to a CTE rather than to a real table.

    This is resolved per scope: a CTE name only hides a real table inside the query it is defined for,
    and names are compared the way PostgreSQL does (unquoted names fold to lower case, quoted ones are
    exact). Anything not positively identified as a CTE reference is treated as a real table and checked.
    """
    ids: set[int] = set()
    for scope in scopes:
        names: set[str] = set()
        for cte_scope in scope.cte_sources.values():
            cte = cte_scope.expression.parent
            alias = cte.args.get("alias") if isinstance(cte, exp.CTE) else None
            if alias is not None and isinstance(alias.this, exp.Identifier):
                names.add(_fold(alias.this))
        for table in scope.tables:
            if table.args.get("db") or table.args.get("catalog") or not isinstance(table.this, exp.Identifier):
                continue
            if _fold(table.this) in names:
                ids.add(id(table))
    return ids


def _check_table(table: exp.Table) -> str | None:
    if table.args.get("catalog") is not None:
        return "Cross-database references are not allowed."
    db = table.args.get("db")
    schema = _fold(db) if db is not None else ""
    if schema in FORBIDDEN_SCHEMAS or (schema and schema not in ALLOWED_SCHEMAS):
        return f"Access to schema '{schema}' is not allowed."
    if not isinstance(table.this, exp.Identifier):
        return "Table functions are not allowed."  # FROM generate_series(...), FROM pg_read_file(...)
    name = _fold(table.this)
    if name not in ALLOWED_TABLES:
        return f"Table '{name}' is not in the allow-list."
    return None


def _check_tables(statement: exp.Expression) -> tuple[str | None, _Analysis | None]:
    try:
        scopes = traverse_scope(statement)
    except Exception:  # sqlglot could not analyse the query: refuse rather than guess
        return "SQL could not be analysed.", None
    cte_refs = _cte_reference_ids(scopes)

    real_tables: list[exp.Table] = []
    # Every Table node in the tree is checked, not only those the scope analysis found.
    for table in statement.find_all(exp.Table):
        if id(table) in cte_refs:
            continue
        error = _check_table(table)
        if error:
            return error, None
        real_tables.append(table)
    return None, _Analysis(real_tables, {id(scope.expression): scope for scope in scopes})


def _check_no_system_schema_references(statement: exp.Expression) -> str | None:
    for column in statement.find_all(exp.Column):
        for part in ("db", "catalog"):
            if _fold(column.args.get(part)) in FORBIDDEN_SCHEMAS:
                return "References to system schemas are not allowed."
    for dot in statement.find_all(exp.Dot):  # pg_catalog.some_function(...)
        if isinstance(dot.this, exp.Identifier) and _fold(dot.this) in FORBIDDEN_SCHEMAS:
            return "References to system schemas are not allowed."
    return None


_SIMPLE_CHECKS = (
    _check_select_only,  # step 3
    _check_no_into,  # step 4
    _check_no_writable_cte,  # step 5
    _check_no_session_control,  # step 6
    _check_no_dangerous_functions,  # step 7
    _check_no_locks,  # step 8
)


def _blocking_checks(statement: exp.Expression) -> tuple[str | None, _Analysis | None]:
    for check in _SIMPLE_CHECKS:
        error = check(statement)
        if error:
            return error, None
    error, analysis = _check_tables(statement)  # step 9
    if error:
        return error, None
    error = _check_no_system_schema_references(statement)  # step 10
    if error:
        return error, None
    return None, analysis


# ---------------------------------------------------------------------------
# Step 11: sensitive columns
# ---------------------------------------------------------------------------


def _sensitive_columns(statement: exp.Expression, analysis: _Analysis) -> list[str]:
    aliases: dict[str, set[str]] = defaultdict(set)  # alias or table name -> real table names
    all_tables: set[str] = set()
    for table in analysis.real_tables:
        name = _fold(table.this)
        all_tables.add(name)
        aliases[name].add(name)
        alias = table.args.get("alias")
        if alias is not None and alias.this is not None:
            aliases[_fold(alias.this)].add(name)

    # Output column aliases defined in any SELECT's expression list (e.g. COUNT(*) AS customers).
    # A bare name used in ORDER BY/HAVING that matches an output alias refers to a computed
    # expression, not a real table, so it must not trigger the whole-row reference check.
    output_aliases: set[str] = set()
    for select_node in statement.find_all(exp.Select):
        for expr in select_node.expressions:
            if isinstance(expr, exp.Alias):
                alias_id = expr.args.get("alias")
                if isinstance(alias_id, exp.Identifier):
                    output_aliases.add(_fold(alias_id))

    hits: set[tuple[str, str]] = set()

    def add_whole_table(table: str) -> None:
        hits.update((table, column) for column in SENSITIVE_BY_TABLE.get(table, ()))

    for column in statement.find_all(exp.Column):
        qualifier = column.args.get("table")
        if isinstance(column.this, exp.Star):  # c.*
            for table in aliases.get(_fold(qualifier), set()):
                add_whole_table(table)
        elif qualifier is not None:  # c.email, customers.email
            name = _fold(column.this)
            hits.update((table, name) for table in aliases.get(_fold(qualifier), ()) if (table, name) in SENSITIVE_COLUMNS)
        else:  # email
            name = _fold(column.this)
            # A bare table alias is a whole-row reference: SELECT c, row_to_json(c), to_jsonb(customers).
            # Skip output column aliases (e.g. COUNT(*) AS customers used in ORDER BY).
            if name not in output_aliases:
                for table in aliases.get(name, ()):
                    add_whole_table(table)
            hits.update((table, name) for table in all_tables if (table, name) in SENSITIVE_COLUMNS)

    for star in statement.find_all(exp.Star):  # SELECT *
        parent = star.parent
        if isinstance(parent, (exp.Column, exp.Count)):  # c.* is handled above; COUNT(*) returns no column values
            continue
        select = star.find_ancestor(exp.Select)
        if select is not None and isinstance(select.parent, exp.Exists):  # EXISTS (SELECT * ...) returns no rows
            continue
        scope = analysis.scope_by_select.get(id(select)) if select is not None else None
        if scope is None:
            tables = all_tables
        else:
            tables = {_fold(source.this) for source in scope.sources.values() if isinstance(source, exp.Table)}
        for table in tables:
            add_whole_table(table)

    return sorted(f"{table}.{column}" for table, column in hits)


# ---------------------------------------------------------------------------
# Step 13: row limit
# ---------------------------------------------------------------------------


def _limit_value(limit: exp.Expression) -> int | None:
    """The LIMIT as an integer, or None if it is anything but a plain non-negative integer literal."""
    if not isinstance(limit, exp.Limit):
        return None
    value = limit.expression
    if isinstance(value, exp.Literal) and not value.is_string and re.fullmatch(r"\d+", value.this):
        return int(value.this)
    return None


def _enforce_limit(statement: exp.Expression, warnings: list[str]) -> tuple[exp.Expression | None, str | None]:
    """Return (statement with a LIMIT of at most MAX_ROWS, error).

    Only the outermost LIMIT counts. A LIMIT inside a subquery bounds that subquery, not the rows the
    query returns, so looking for any LIMIT in the tree would let ``... JOIN (SELECT ... LIMIT 1) x``
    through unbounded.
    """
    limit = statement.args.get("limit")
    if limit is None:
        warnings.append(f"LIMIT {MAX_ROWS} added automatically.")
        return statement.limit(MAX_ROWS), None
    if not isinstance(limit, exp.Limit):  # FETCH FIRST n ROWS ONLY
        return None, "Use LIMIT instead of FETCH FIRST."
    value = _limit_value(limit)
    if value is None:
        return None, "LIMIT must be a plain integer."
    if value > MAX_ROWS:
        limit.set("expression", exp.Literal.number(MAX_ROWS))
        warnings.append(f"LIMIT reduced to {MAX_ROWS}.")
    return statement, None


def _reverified(final_sql: str) -> bool:
    """Parse the SQL that will be executed and check it again from scratch."""
    try:
        parsed = [p for p in sqlglot.parse(final_sql, dialect=DIALECT) if p is not None]
    except Exception:
        return False
    if len(parsed) != 1:
        return False
    statement = parsed[0]
    error, _ = _blocking_checks(statement)
    if error:
        return False
    value = _limit_value(statement.args.get("limit"))
    return value is not None and value <= MAX_ROWS


# ---------------------------------------------------------------------------
# The pipeline
# ---------------------------------------------------------------------------


def _validate(sql: str) -> ValidationResult:
    if not isinstance(sql, str):
        return _reject("SQL could not be parsed.")
    if len(sql) > MAX_SQL_LENGTH:
        return _reject(f"SQL is too long (at most {MAX_SQL_LENGTH} characters).")
    if "\x00" in sql:
        return _reject("SQL could not be parsed.")

    # Step 1: parse.
    try:
        parsed = sqlglot.parse(sql.strip(), dialect=DIALECT)
    except (SqlglotError, RecursionError):
        return _reject("SQL could not be parsed.")
    statements = [p for p in parsed if p is not None]  # a trailing ";" or ";;" is an empty statement
    if not statements:
        return _reject("SQL could not be parsed.")

    # Step 2: one statement only.
    if len(statements) != 1:
        return _reject("Only a single SQL statement is allowed.")
    statement = statements[0]

    # Steps 3-10.
    error, analysis = _blocking_checks(statement)
    if error:
        return _reject(error)
    assert analysis is not None

    result = ValidationResult(valid=True, sql=None)

    # Step 11: sensitive columns.
    sensitive = _sensitive_columns(statement, analysis)
    if sensitive:
        result.sensitive_columns = sensitive
        result.needs_approval = True
        result.warnings.append(f"Reads sensitive columns ({', '.join(sensitive)}): a reviewer must approve it.")

    # Step 12: cost.
    referenced_tables = {_fold(table.this) for table in analysis.real_tables}
    estimate = estimate_cost(statement, referenced_tables)
    result.cost_estimate = estimate
    if estimate.rows_scanned >= APPROVAL_ROW_SCAN_THRESHOLD:
        result.needs_approval = True
        result.warnings.append("Query may scan a large number of rows.")
    join_count = count_joins(statement)
    if join_count > MAX_JOINS_BEFORE_APPROVAL:
        result.needs_approval = True
        result.warnings.append(f"Query has {join_count} joins — a reviewer will need to approve it.")

    # Step 13: row limit, then serialise (without comments) and check what will actually run.
    statement, error = _enforce_limit(statement, result.warnings)
    if error:
        return _reject(error)
    final_sql = statement.sql(dialect=DIALECT, comments=False)
    if not _reverified(final_sql):
        return _reject("The query could not be safely normalised.")
    result.sql = final_sql
    return result


def validate(sql: str) -> ValidationResult:
    """Decide whether ``sql`` may run. Never raises: any internal failure is a rejection."""
    try:
        return _validate(sql)
    except RecursionError:
        return _reject("SQL is too deeply nested.")
    except Exception as error:  # fail closed; do not log the SQL, it may contain personal data
        logger.warning("SQL validator failed internally (%s); the query was rejected.", type(error).__name__)
        return _reject("SQL could not be analysed.")
