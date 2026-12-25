"""The SQL policy: every allow-list, deny-list and threshold lives here and nowhere else.

The validator (validator.py) and the cost heuristic (cost.py) read these values; nothing else in the
code base may hard-code a table, column, function or limit. tests/security/test_policy.py checks that
the lists still match the real database models.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# What may be read
# ---------------------------------------------------------------------------

ALLOWED_TABLES: frozenset[str] = frozenset(
    {
        "customers",
        "categories",
        "suppliers",
        "products",
        "promotions",
        "orders",
        "order_items",
        "payments",
        "shipments",
        "inventory",
        "returns",
        "reviews",
    }
)

# A table may be written with no schema or with one of these. Anything else is refused.
ALLOWED_SCHEMAS: frozenset[str] = frozenset({"public"})

FORBIDDEN_SCHEMAS: frozenset[str] = frozenset(
    {"pg_catalog", "information_schema", "pg_toast", "pg_temp", "pg_toast_temp"}
)

# ---------------------------------------------------------------------------
# Sensitive columns: readable, but a reviewer must approve the query first
# ---------------------------------------------------------------------------

SENSITIVE_COLUMNS: frozenset[tuple[str, str]] = frozenset(
    {
        # (table_name, column_name)
        ("customers", "full_name"),
        ("customers", "email"),
        ("customers", "phone"),
        ("suppliers", "contact_email"),
        ("products", "cost_price"),
    }
)

# A table's sensitive column names, for fast lookup.
SENSITIVE_BY_TABLE: dict[str, frozenset[str]] = {
    table: frozenset(col for t, col in SENSITIVE_COLUMNS if t == table) for table in {t for t, _ in SENSITIVE_COLUMNS}
}

# ---------------------------------------------------------------------------
# Limits
# ---------------------------------------------------------------------------

MAX_ROWS: int = 1000
MAX_SQL_LENGTH: int = 8_000  # characters; also the request-body limit of POST /query/validate

# ---------------------------------------------------------------------------
# Cost heuristic
# ---------------------------------------------------------------------------

# Approximate row counts for cost estimates. Keep in sync with the data.
TABLE_ROW_ESTIMATES: dict[str, int] = {
    "customers": 2_000,
    "categories": 10,
    "suppliers": 40,
    "products": 300,
    "promotions": 15,
    "orders": 20_000,
    "order_items": 50_000,
    "payments": 21_000,
    "shipments": 19_000,
    "inventory": 300,
    "returns": 3_700,
    "reviews": 5_000,
}
DEFAULT_TABLE_ROWS: int = 1_000  # for a table missing from the estimates above
MAX_ESTIMATED_ROWS: int = 10**12  # cap, so a Cartesian product cannot overflow a number type

# Thresholds for cost warnings (do not trigger approval, just surface a warning to the analyst).
APPROVAL_ROW_SCAN_THRESHOLD: int = 500_000
MAX_JOINS_BEFORE_APPROVAL: int = 4

# ---------------------------------------------------------------------------
# Functions that must never run
# ---------------------------------------------------------------------------

DANGEROUS_FUNCTIONS: frozenset[str] = frozenset(
    {
        "pg_sleep",
        "pg_read_file",
        "pg_write_file",
        "pg_ls_dir",
        "pg_cancel_backend",
        "pg_terminate_backend",
        "pg_execute_server_program",
        "lo_import",
        "lo_export",
        "lo_create",
        "lo_unlink",
        "inet_client_addr",
        "inet_server_addr",
        # Added: a SELECT can still change the session or run a SQL string it builds itself.
        "set_config",  # SET statement_timeout = 0 written as a function call
        "current_setting",  # reads server settings
        "nextval",  # changes sequences
        "currval",
        "setval",
        "lastval",
        "ts_stat",  # runs the SQL text it is given
    }
)

# Whole families, so a function missing from the list above is still refused: every pg_* admin and
# file function, large objects, dblink, and the *_to_xml functions that execute a query string.
DANGEROUS_FUNCTION_PREFIXES: tuple[str, ...] = (
    "pg_",
    "lo_",
    "dblink",
    "query_to_",
    "table_to_",
    "cursor_to_",
    "schema_to_",
    "database_to_",
    "txid_",
)
