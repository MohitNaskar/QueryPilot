"""Unit tests for validate(): pure Python, no database.

Layout: valid queries, the 15 reference queries, rejected queries, bypass attempts, sensitive columns,
cost heuristics, and the validator's own failure behaviour.
"""

from __future__ import annotations

import re

import pytest
import sqlglot
from sqlglot import exp

from app.security import ValidationResult, policy, validate
from app.security import validator as validator_module
from tests.db.conftest import DATA_DIR


def ok(sql: str) -> ValidationResult:
    result = validate(sql)
    assert result.valid, result.errors
    assert result.errors == []
    assert_safe_output(result)
    return result


def bad(sql: str, fragment: str) -> ValidationResult:
    result = validate(sql)
    assert not result.valid, f"expected a rejection, got: {result.sql}"
    assert result.sql is None
    assert result.errors and fragment in result.errors[0], result.errors
    assert result.warnings == [] and result.sensitive_columns == [] and not result.needs_approval
    assert result.cost_estimate is None
    return result


def assert_safe_output(result: ValidationResult) -> None:
    """What the executor will run: one statement, a plain integer LIMIT at the top, no comments."""
    parsed = sqlglot.parse(result.sql, dialect="postgres")
    assert len(parsed) == 1
    limit = parsed[0].args.get("limit")
    assert isinstance(limit, exp.Limit) and int(limit.expression.this) <= policy.MAX_ROWS
    assert "--" not in result.sql and "/*" not in result.sql


# --------------------------------------------------------------------------- valid queries

VALID = {
    "simple where": "SELECT id, country FROM customers WHERE country = 'Germany'",
    "join two tables": "SELECT o.id, p.amount FROM orders o JOIN payments p ON p.order_id = o.id WHERE p.status = 'paid'",
    "group by having order by": (
        "SELECT country, COUNT(*) AS n FROM customers GROUP BY country HAVING COUNT(*) > 10 ORDER BY n DESC"
    ),
    "read-only cte": "WITH big AS (SELECT id FROM orders WHERE status = 'delivered') SELECT COUNT(*) FROM big",
    "chained ctes": (
        "WITH a AS (SELECT id FROM orders), b AS (SELECT id FROM a WHERE id > 5) SELECT COUNT(*) FROM b"
    ),
    "subquery in where": "SELECT id FROM orders WHERE customer_id IN (SELECT id FROM customers WHERE country = 'France')",
    "exists subquery": "SELECT id FROM orders o WHERE EXISTS (SELECT 1 FROM payments p WHERE p.order_id = o.id)",
    "window function": "SELECT id, ROW_NUMBER() OVER (PARTITION BY country ORDER BY created_at) AS rn FROM customers",
    "aggregates": "SELECT COUNT(*), SUM(amount), AVG(amount), MAX(amount), MIN(amount) FROM payments",
    "filter clause and cast": (
        "SELECT SUM(amount) FILTER (WHERE status = 'paid')::numeric / NULLIF(COUNT(*), 0) FROM payments"
    ),
    "case expression": "SELECT CASE WHEN amount > 100 THEN 'big' ELSE 'small' END AS size FROM payments",
    "date functions": "SELECT DATE_TRUNC('month', order_date) AS m, COUNT(*) FROM orders GROUP BY 1",
    "union": "SELECT id FROM orders UNION SELECT id FROM payments",
    "union all with limits": "(SELECT id FROM orders LIMIT 5) UNION ALL (SELECT id FROM payments LIMIT 5)",
    "distinct": "SELECT DISTINCT country FROM customers",
    "like": "SELECT id FROM customers WHERE country ILIKE 'ger%'",
    "offset": "SELECT id FROM orders ORDER BY id LIMIT 10 OFFSET 20",
    "trailing semicolon": "SELECT id FROM orders;",
    "lower case keywords": "select id from orders where status = 'delivered'",
    "public schema": "SELECT id FROM public.orders",
    "quoted identifiers": 'SELECT "id" FROM "orders"',
    "no tables at all": "SELECT 1",
    "comment is dropped": "SELECT id FROM orders -- and then some text",
    "block comment is dropped": "SELECT id /* note */ FROM orders",
    "cte name that is not a table": "WITH recent AS (SELECT id FROM orders) SELECT id FROM recent",
    "self join": "SELECT a.id FROM products a JOIN products b ON a.category_id = b.category_id",
}


@pytest.mark.parametrize("sql", VALID.values(), ids=VALID.keys())
def test_valid_queries(sql: str) -> None:
    result = ok(sql)
    assert result.cost_estimate is not None


def test_query_without_limit_gets_one() -> None:
    result = ok("SELECT id FROM customers")
    assert result.sql == "SELECT id FROM customers LIMIT 1000"
    assert result.warnings == ["LIMIT 1000 added automatically."]


def test_limit_within_the_maximum_is_kept() -> None:
    result = ok("SELECT id FROM customers LIMIT 500")
    assert result.sql == "SELECT id FROM customers LIMIT 500"
    assert result.warnings == []


def test_limit_of_exactly_the_maximum_is_kept() -> None:
    result = ok("SELECT id FROM customers LIMIT 1000")
    assert result.sql.endswith("LIMIT 1000") and result.warnings == []


def test_limit_above_the_maximum_is_reduced() -> None:
    result = ok("SELECT id FROM customers LIMIT 2000")
    assert result.sql == "SELECT id FROM customers LIMIT 1000"
    assert result.warnings == ["LIMIT reduced to 1000."]


def test_limit_zero_and_offset_are_kept() -> None:
    assert ok("SELECT id FROM customers LIMIT 0").sql.endswith("LIMIT 0")
    assert "OFFSET 20" in ok("SELECT id FROM orders LIMIT 5 OFFSET 20").sql


def test_union_gets_a_limit_on_the_whole_result() -> None:
    result = ok("SELECT id FROM orders UNION SELECT id FROM payments")
    assert result.sql == "SELECT id FROM orders UNION SELECT id FROM payments LIMIT 1000"


def test_the_rewritten_sql_is_stable() -> None:
    first = ok("select o.id from orders o where o.status='delivered' -- note")
    assert ok(first.sql).sql == first.sql
    assert ok(first.sql).warnings == []  # nothing left to add or reduce


def test_comments_cannot_hide_text_in_the_output() -> None:
    result = ok("SELECT id FROM orders -- ; DROP TABLE customers")
    assert "DROP" not in result.sql and "--" not in result.sql


# --------------------------------------------------------------------------- the 15 reference queries

MARKDOWN = (DATA_DIR / "test_questions.md").read_text(encoding="utf-8")
SQL_BLOCKS = re.findall(r"```sql\n(.*?)```", MARKDOWN, re.S)
SHARED_CTE, REFERENCE_QUERIES = SQL_BLOCKS[0].strip(), [b.strip().rstrip(";") for b in SQL_BLOCKS[1:]]


def reference_sql(number: int) -> str:
    query = REFERENCE_QUERIES[number - 1]
    if query.startswith("WITH "):
        return f"{SHARED_CTE},\n{query[len('WITH '):]}"
    return f"{SHARED_CTE}\n{query}"


# Which reference queries a reviewer has to approve, and why (see test_questions.md).
REFERENCE_APPROVAL = {
    4: {"customers.full_name"},  # names the top customers
    6: set(),  # approved only because it has 5 joins
    15: {"products.cost_price"},  # gross margin uses the cost price
}


def test_there_are_fifteen_reference_queries() -> None:
    assert len(REFERENCE_QUERIES) == 15


@pytest.mark.parametrize("number", range(1, 16))
def test_reference_queries_are_valid(number: int) -> None:
    result = ok(reference_sql(number))
    assert set(result.sensitive_columns) == REFERENCE_APPROVAL.get(number, set())
    assert result.needs_approval == (number in REFERENCE_APPROVAL)
    if number == 6:
        assert any("5 joins" in w for w in result.warnings)
    if number == 1:
        assert result.sql.endswith("LIMIT 1")  # the query's own LIMIT is kept


# --------------------------------------------------------------------------- rejected queries

REJECTED = {
    "insert": ("INSERT INTO customers (full_name) VALUES ('x')", "Only SELECT statements are allowed. Got: Insert."),
    "update": ("UPDATE customers SET country = 'x'", "Only SELECT statements are allowed. Got: Update."),
    "delete": ("DELETE FROM customers", "Only SELECT statements are allowed. Got: Delete."),
    "drop": ("DROP TABLE customers", "Only SELECT statements are allowed. Got: Drop."),
    "create": ("CREATE TABLE t (id int)", "Only SELECT statements are allowed. Got: Create."),
    "alter": ("ALTER TABLE customers ADD COLUMN x int", "Only SELECT statements are allowed"),
    "truncate": ("TRUNCATE customers", "Only SELECT statements are allowed. Got: TruncateTable."),
    "grant": ("GRANT ALL ON customers TO public", "Only SELECT statements are allowed. Got: Grant."),
    "writable cte (insert)": (
        "WITH bad AS (INSERT INTO customers (full_name) VALUES ('x') RETURNING id) SELECT * FROM bad",
        "Data-modifying CTEs are not allowed.",
    ),
    "writable cte (delete)": (
        "WITH gone AS (DELETE FROM orders RETURNING id) SELECT COUNT(*) FROM gone",
        "Data-modifying CTEs are not allowed.",
    ),
    "writable cte (update)": (
        "WITH u AS (UPDATE orders SET status = 'x' RETURNING id) SELECT * FROM u",
        "Data-modifying CTEs are not allowed.",
    ),
    "select into": ("SELECT * INTO new_table FROM customers", "SELECT INTO is not allowed."),
    "set": ("SET statement_timeout = '1s'", "Session control statements are not allowed."),
    "set local": ("SET LOCAL statement_timeout = 0", "Session control statements are not allowed."),
    "reset": ("RESET ALL", "Session control statements are not allowed."),
    "show": ("SHOW statement_timeout", "Session control statements are not allowed."),
    "copy": ("COPY customers TO STDOUT", "COPY is not allowed."),
    "explain": ("EXPLAIN SELECT * FROM customers", "EXPLAIN is not allowed."),
    "explain analyze": ("EXPLAIN ANALYZE SELECT * FROM customers", "EXPLAIN is not allowed."),
    "call": ("CALL some_procedure()", "Session control statements are not allowed."),
    "execute": ("EXECUTE my_plan", "Session control statements are not allowed."),
    "begin": ("BEGIN", "Session control statements are not allowed."),
    "commit": ("COMMIT", "Session control statements are not allowed."),
    "pg_sleep": ("SELECT pg_sleep(10)", "Function 'pg_sleep' is not allowed."),
    "pg_read_file": ("SELECT pg_read_file('/etc/passwd')", "Function 'pg_read_file' is not allowed."),
    "lo_import": ("SELECT lo_import('/etc/passwd')", "Function 'lo_import' is not allowed."),
    "inet_client_addr": ("SELECT inet_client_addr()", "Function 'inet_client_addr' is not allowed."),
    "two statements": ("SELECT * FROM customers; SELECT * FROM orders", "Only a single SQL statement is allowed."),
    "statement then drop": ("SELECT 1; DROP TABLE customers", "Only a single SQL statement is allowed."),
    "app table": ("SELECT * FROM users", "Table 'users' is not in the allow-list."),
    "refresh tokens": ("SELECT * FROM refresh_tokens", "Table 'refresh_tokens' is not in the allow-list."),
    "audit log": ("SELECT * FROM audit_logs", "Table 'audit_logs' is not in the allow-list."),
    "migration table": ("SELECT * FROM alembic_version", "Table 'alembic_version' is not in the allow-list."),
    "pg_class": ("SELECT * FROM pg_class", "Table 'pg_class' is not in the allow-list."),
    "pg_catalog": ("SELECT * FROM pg_catalog.pg_tables", "Access to schema 'pg_catalog' is not allowed."),
    "information_schema": ("SELECT * FROM information_schema.tables", "Access to schema 'information_schema' is not allowed."),
    "other schema": ("SELECT * FROM other.customers", "Access to schema 'other' is not allowed."),
    "cross database": ("SELECT * FROM shop_analytics.public.customers", "Cross-database references are not allowed."),
    "for update": ("SELECT * FROM customers FOR UPDATE", "FOR UPDATE and FOR SHARE are not allowed."),
    "for share": ("SELECT * FROM customers FOR SHARE", "FOR UPDATE and FOR SHARE are not allowed."),
    "unparseable": ("SELECT * FRUM customers", "SQL could not be parsed."),
    "unterminated string": ("SELECT 'abc", "SQL could not be parsed."),
    "empty": ("", "SQL could not be parsed."),
    "only whitespace": ("   \n\t ", "SQL could not be parsed."),
    "only a semicolon": (";", "SQL could not be parsed."),
    "limit subquery": ("SELECT * FROM customers LIMIT (SELECT 1)", "LIMIT must be a plain integer."),
    "limit all": ("SELECT * FROM customers LIMIT ALL", "LIMIT must be a plain integer."),
    "limit negative": ("SELECT * FROM customers LIMIT -1", "LIMIT must be a plain integer."),
    "limit expression": ("SELECT * FROM customers LIMIT 1 + 1", "LIMIT must be a plain integer."),
    "limit decimal": ("SELECT * FROM customers LIMIT 1.5", "LIMIT must be a plain integer."),
    "limit null": ("SELECT * FROM customers LIMIT NULL", "LIMIT must be a plain integer."),
    "fetch first": ("SELECT * FROM customers FETCH FIRST 5 ROWS ONLY", "Use LIMIT instead of FETCH FIRST."),
    "values": ("VALUES (1), (2)", "Only SELECT statements are allowed. Got: Values."),
    "parenthesised select": ("(SELECT * FROM customers)", "Only SELECT statements are allowed. Got: Subquery."),
    "recursive cte": (
        "WITH RECURSIVE r AS (SELECT 1 AS n UNION ALL SELECT n + 1 FROM r) SELECT * FROM r",
        "Recursive CTEs are not allowed.",
    ),
    "table function in from": ("SELECT * FROM generate_series(1, 10)", "Table functions are not allowed."),
    "set returning pg function in from": ("SELECT * FROM pg_ls_dir('.')", "Function 'pg_ls_dir' is not allowed."),
}


@pytest.mark.parametrize("sql,fragment", REJECTED.values(), ids=REJECTED.keys())
def test_rejected_queries(sql: str, fragment: str) -> None:
    bad(sql, fragment)


def test_nul_byte_is_rejected() -> None:
    bad("SELECT 1\x00", "SQL could not be parsed.")


def test_overlong_sql_is_rejected() -> None:
    bad("SELECT 1 /*" + "x" * policy.MAX_SQL_LENGTH + "*/", "too long")


def test_deeply_nested_sql_is_rejected_not_a_crash() -> None:
    bad("SELECT " + "(" * 3000 + "1" + ")" * 3000, "SQL could not be")


@pytest.mark.parametrize("value", [None, 5, b"SELECT 1", ["SELECT 1"]])
def test_non_string_input_is_rejected(value) -> None:
    result = validate(value)  # type: ignore[arg-type]
    assert not result.valid and result.sql is None


# --------------------------------------------------------------------------- bypass attempts


FUNCTION_BYPASSES = {
    "set_config turns off the timeout": "SELECT set_config('statement_timeout', '0', false)",
    "set_config turns off read-only": "SELECT set_config('default_transaction_read_only', 'off', false)",
    "set_config schema-qualified": "SELECT pg_catalog.set_config('statement_timeout', '0', false)",
    "current_setting": "SELECT current_setting('data_directory')",
    "query_to_xml runs a string": "SELECT query_to_xml('select * from pg_authid', true, true, '')",
    "table_to_xml": "SELECT table_to_xml('users', true, true, '')",
    "nextval": "SELECT nextval('customers_id_seq')",
    "setval": "SELECT setval('customers_id_seq', 1)",
    "ts_stat runs a string": "SELECT * FROM ts_stat('select 1')",
    "dblink": "SELECT dblink('host=elsewhere', 'select 1')",
    "pg_advisory_lock": "SELECT pg_advisory_lock(1)",
    "pg_notify": "SELECT pg_notify('channel', 'payload')",
    "pg_terminate_backend": "SELECT pg_terminate_backend(1)",
    "pg_stat_file": "SELECT pg_stat_file('/etc/passwd')",
    "pg_ prefix, any case": "SELECT PG_Read_Binary_File('/etc/passwd')",
    "quoted name": 'SELECT "PG_SLEEP"(10)',
    "schema-qualified": "SELECT pg_catalog.pg_sleep(10)",
    "inside a cte": "WITH x AS (SELECT pg_sleep(10)) SELECT * FROM x",
    "inside a subquery": "SELECT id FROM customers WHERE id = (SELECT pg_sleep(1)::text::int)",
    "inside a where": "SELECT id FROM customers WHERE pg_sleep(10) IS NULL",
    "inside a limit": "SELECT id FROM customers LIMIT (SELECT lo_import('/etc/passwd'))",
    "txid": "SELECT txid_current()",
    "large object": "SELECT lo_get(1234)",
}


@pytest.mark.parametrize("sql", FUNCTION_BYPASSES.values(), ids=FUNCTION_BYPASSES.keys())
def test_dangerous_function_variants(sql: str) -> None:
    result = validate(sql)
    assert not result.valid and result.sql is None
    assert "is not allowed" in result.errors[0] or "not in the allow-list" in result.errors[0]


def test_a_limit_inside_a_subquery_does_not_count_as_the_limit() -> None:
    """Looking for *any* LIMIT in the tree would let this through unbounded."""
    result = ok("SELECT * FROM orders o JOIN (SELECT order_id FROM payments LIMIT 1) y ON y.order_id = o.id")
    assert result.sql.endswith("ON y.order_id = o.id LIMIT 1000")
    assert result.warnings == ["LIMIT 1000 added automatically."]


def test_a_limit_inside_a_cte_does_not_count_as_the_limit() -> None:
    result = ok("WITH x AS (SELECT id FROM orders LIMIT 5) SELECT * FROM x CROSS JOIN customers")
    assert result.sql.endswith("LIMIT 1000")


def test_a_huge_inner_limit_is_not_rewritten_only_the_outer_one_matters() -> None:
    result = ok("SELECT * FROM (SELECT id FROM orders LIMIT 5000) t")
    assert result.sql.endswith("LIMIT 1000") and "LIMIT 5000" in result.sql


def test_union_branch_limits_do_not_count_as_the_limit() -> None:
    result = ok("(SELECT id FROM orders LIMIT 1) UNION ALL (SELECT id FROM payments LIMIT 1)")
    assert result.sql.endswith(") LIMIT 1000")


def test_a_cte_name_only_hides_a_table_inside_its_own_query() -> None:
    """pg_authid is a CTE in the derived table, but a real table in the outer query."""
    bad(
        "SELECT * FROM (WITH pg_authid AS (SELECT 1) SELECT * FROM pg_authid) a, pg_authid",
        "Table 'pg_authid' is not in the allow-list.",
    )


def test_a_derived_table_alias_does_not_hide_a_table() -> None:
    bad("SELECT * FROM (SELECT 1) AS pg_authid, pg_authid", "Table 'pg_authid' is not in the allow-list.")


def test_quoted_cte_name_does_not_hide_the_folded_table_name() -> None:
    """In PostgreSQL FROM PG_AUTHID means pg_authid, which is not the CTE called "PG_AUTHID"."""
    bad('WITH "PG_AUTHID" AS (SELECT 1) SELECT * FROM PG_AUTHID', "Table 'pg_authid' is not in the allow-list.")


def test_a_cte_with_a_forbidden_name_is_fine_when_it_is_really_a_cte() -> None:
    ok("WITH pg_authid AS (SELECT id FROM customers) SELECT * FROM pg_authid")


def test_a_cte_cannot_see_a_later_cte() -> None:
    bad("WITH a AS (SELECT * FROM b), b AS (SELECT 1) SELECT * FROM a", "Table 'b' is not in the allow-list.")


def test_a_table_alias_does_not_launder_a_forbidden_table() -> None:
    bad("WITH t AS (SELECT 1) SELECT * FROM pg_authid AS t", "Table 'pg_authid' is not in the allow-list.")


def test_forbidden_tables_hidden_in_subqueries_and_ctes() -> None:
    for sql in (
        "SELECT * FROM customers WHERE id IN (SELECT id FROM users)",
        "WITH x AS (SELECT * FROM users) SELECT * FROM x",
        "SELECT (SELECT COUNT(*) FROM users) FROM customers",
        "SELECT * FROM customers c JOIN users u ON u.id = c.id",
        "SELECT id FROM orders UNION SELECT id FROM users",
    ):
        bad(sql, "Table 'users' is not in the allow-list.")


def test_comments_cannot_split_or_hide_statements() -> None:
    bad("SELECT 1; /* hidden */ DROP TABLE customers", "Only a single SQL statement is allowed.")
    bad("SELECT 1 /* x */ ; /* y */ SELECT 2", "Only a single SQL statement is allowed.")
    bad("SELECT 1;\nSET statement_timeout = 0", "Only a single SQL statement is allowed.")


def test_quoted_and_cased_table_names() -> None:
    ok('SELECT id FROM "customers"')
    ok("SELECT id FROM CUSTOMERS")
    bad('SELECT * FROM "Customers"', "Table 'Customers' is not in the allow-list.")  # a different table in PostgreSQL
    bad('SELECT * FROM "USERS"', "not in the allow-list")


def test_column_references_to_system_schemas() -> None:
    bad("SELECT pg_catalog.pg_tables.tablename FROM customers", "References to system schemas are not allowed.")
    bad("SELECT information_schema.columns.column_name FROM customers", "References to system schemas are not allowed.")


# --------------------------------------------------------------------------- sensitive columns

NEEDS_APPROVAL = {
    "plain": ("SELECT email FROM customers", {"customers.email"}),
    "aliased": ("SELECT c.email FROM customers c", {"customers.email"}),
    "table qualified": ("SELECT customers.email FROM customers", {"customers.email"}),
    "schema qualified": ("SELECT public.customers.email FROM customers", {"customers.email"}),
    "three columns": (
        "SELECT full_name, email, phone FROM customers",
        {"customers.full_name", "customers.email", "customers.phone"},
    ),
    "cost price": ("SELECT cost_price FROM products", {"products.cost_price"}),
    "supplier email": ("SELECT contact_email FROM suppliers", {"suppliers.contact_email"}),
    "star on a sensitive table": (
        "SELECT * FROM customers",
        {"customers.full_name", "customers.email", "customers.phone"},
    ),
    "join": ("SELECT o.id, c.email FROM orders o JOIN customers c ON o.customer_id = c.id", {"customers.email"}),
    "upper case": ("SELECT EMAIL FROM CUSTOMERS", {"customers.email"}),
    "in a where only": ("SELECT id FROM customers WHERE email = 'a@example.com'", {"customers.email"}),
    "in an aggregate": ("SELECT COUNT(DISTINCT c.email) FROM customers c", {"customers.email"}),
    "unqualified in a join": (
        "SELECT email FROM orders o JOIN customers c ON o.customer_id = c.id",
        {"customers.email"},
    ),
    "qualified star": (
        "SELECT c.* FROM orders o JOIN customers c ON o.customer_id = c.id",
        {"customers.full_name", "customers.email", "customers.phone"},
    ),
    "whole row reference": (
        "SELECT c FROM customers c",
        {"customers.full_name", "customers.email", "customers.phone"},
    ),
    "whole row to json": (
        "SELECT row_to_json(c) FROM customers c",
        {"customers.full_name", "customers.email", "customers.phone"},
    ),
    "whole row by table name": (
        "SELECT to_jsonb(customers) FROM customers",
        {"customers.full_name", "customers.email", "customers.phone"},
    ),
    "whole row field access": (
        "SELECT (c).email FROM customers c",
        {"customers.full_name", "customers.email", "customers.phone"},
    ),
    "through a cte": ("WITH x AS (SELECT email FROM customers) SELECT * FROM x", {"customers.email"}),
    "through a derived table": ("SELECT t.email FROM (SELECT email FROM customers) t", {"customers.email"}),
    "star inside a derived table": (
        "SELECT t.id FROM (SELECT * FROM customers) t",
        {"customers.full_name", "customers.email", "customers.phone"},
    ),
    "star on suppliers": ("SELECT * FROM suppliers", {"suppliers.contact_email"}),
    "star on products": ("SELECT * FROM products", {"products.cost_price"}),
    "in a union branch": ("SELECT id FROM orders UNION SELECT id FROM customers WHERE email IS NOT NULL", {"customers.email"}),
}


@pytest.mark.parametrize("sql,columns", NEEDS_APPROVAL.values(), ids=NEEDS_APPROVAL.keys())
def test_sensitive_columns_need_approval(sql: str, columns: set[str]) -> None:
    result = ok(sql)
    assert result.needs_approval is True
    assert set(result.sensitive_columns) == columns
    assert result.sensitive_columns == sorted(result.sensitive_columns)
    assert any("sensitive" in w for w in result.warnings)


NO_APPROVAL = {
    "non-sensitive columns": "SELECT id, country, created_at FROM customers",
    "product price": "SELECT name, list_price FROM products",
    "star on a table without sensitive columns": "SELECT * FROM categories",
    "count star on a sensitive table": "SELECT COUNT(*) FROM customers",
    "count star with a filter": "SELECT COUNT(*) FROM customers WHERE country = 'France'",
    "exists star on a sensitive table": (
        "SELECT o.id FROM orders o WHERE EXISTS (SELECT * FROM customers c WHERE c.id = o.customer_id)"
    ),
    "star over a derived table": "SELECT * FROM (SELECT id FROM customers) t",
    "star over a cte": "WITH x AS (SELECT id FROM customers) SELECT * FROM x",
    "a column that only looks sensitive": "SELECT email FROM (SELECT 1 AS email) t",
    "join on ids only": "SELECT o.id, c.country FROM orders o JOIN customers c ON c.id = o.customer_id",
}


@pytest.mark.parametrize("sql", NO_APPROVAL.values(), ids=NO_APPROVAL.keys())
def test_non_sensitive_queries_need_no_approval(sql: str) -> None:
    result = ok(sql)
    assert result.sensitive_columns == [] or sql == NO_APPROVAL["a column that only looks sensitive"]
    if sql != NO_APPROVAL["a column that only looks sensitive"]:
        assert result.needs_approval is False
        assert not any("sensitive" in w for w in result.warnings)


# --------------------------------------------------------------------------- cost heuristics


def test_full_table_scan_of_orders_is_estimated_at_the_table_size() -> None:
    result = ok("SELECT id FROM orders")
    assert result.cost_estimate.rows_scanned == policy.TABLE_ROW_ESTIMATES["orders"] == 20_000
    assert result.cost_estimate.plan_cost == 20.0
    assert result.cost_estimate.estimated_seconds == pytest.approx(0.2)
    assert result.needs_approval is False  # large, but below the approval threshold


def test_small_table_query_is_cheap() -> None:
    result = ok("SELECT * FROM categories")
    assert result.cost_estimate.rows_scanned == 10
    assert result.cost_estimate.rows_scanned < ok("SELECT id FROM orders").cost_estimate.rows_scanned
    assert result.needs_approval is False


def test_a_filter_on_every_table_removes_the_join_multiplier() -> None:
    no_filter = ok("SELECT 1 FROM orders o JOIN order_items i ON i.order_id = o.id JOIN products p ON p.id = i.product_id")
    filtered = ok(
        "SELECT 1 FROM orders o JOIN order_items i ON i.order_id = o.id JOIN products p ON p.id = i.product_id "
        "WHERE o.status = 'delivered' AND i.quantity > 1 AND p.id = 5"
    )
    base = 20_000 + 50_000 + 300
    assert no_filter.cost_estimate.rows_scanned == base * 2  # two joins
    assert filtered.cost_estimate.rows_scanned == base


def test_five_joins_need_approval_and_say_why() -> None:
    result = ok(
        "SELECT o.id FROM orders o JOIN customers c ON c.id = o.customer_id "
        "JOIN order_items i ON i.order_id = o.id JOIN products p ON p.id = i.product_id "
        "JOIN categories k ON k.id = p.category_id JOIN suppliers s ON s.id = p.supplier_id"
    )
    assert result.needs_approval is True
    assert result.sensitive_columns == []
    assert "Query has 5 joins — a reviewer will need to approve it." in result.warnings


def test_four_joins_are_still_fine() -> None:
    result = ok(
        "SELECT 1 FROM products a JOIN products b ON b.id = a.id JOIN products c ON c.id = a.id "
        "JOIN products d ON d.id = a.id JOIN products e ON e.id = a.id"
    )
    assert result.needs_approval is False and not any("joins" in w for w in result.warnings)


def test_cross_join_is_a_cartesian_estimate_and_needs_approval() -> None:
    result = ok("SELECT o.id FROM orders o CROSS JOIN customers c")
    assert result.cost_estimate.rows_scanned == (20_000 + 2_000) ** 2
    assert result.needs_approval is True
    assert "Query may scan a large number of rows." in result.warnings


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT o.id FROM orders o, customers c",
        "SELECT o.id FROM orders o JOIN customers c ON TRUE",
        "SELECT o.id FROM orders o JOIN customers c ON 1 = 1",
    ],
    ids=["comma join", "on true", "on 1=1"],
)
def test_joins_without_a_real_condition_count_as_cross_joins(sql: str) -> None:
    result = ok(sql)
    assert result.cost_estimate.rows_scanned == (20_000 + 2_000) ** 2 and result.needs_approval is True


def test_a_lateral_join_is_not_a_cross_join() -> None:
    result = ok(
        "SELECT c.id, x.n FROM customers c LEFT JOIN LATERAL (SELECT COUNT(*) AS n FROM orders o WHERE o.customer_id = c.id) x ON TRUE"
    )
    assert result.cost_estimate.rows_scanned < policy.APPROVAL_ROW_SCAN_THRESHOLD


def test_an_equality_join_is_not_a_cross_join() -> None:
    assert ok("SELECT 1 FROM orders o JOIN customers c ON c.id = o.customer_id").needs_approval is False


def test_the_estimate_is_capped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(policy.TABLE_ROW_ESTIMATES, "orders", 10**7)  # the cap is unreachable with the real sizes
    result = ok("SELECT o.id FROM orders o CROSS JOIN customers c")
    assert result.cost_estimate.rows_scanned == policy.MAX_ESTIMATED_ROWS


def test_a_table_joined_to_itself_is_counted_once() -> None:
    result = ok("SELECT 1 FROM order_items a, order_items b")
    assert result.cost_estimate.rows_scanned == 50_000**2


def test_a_query_without_tables_costs_nothing() -> None:
    assert ok("SELECT 1").cost_estimate.rows_scanned == 0


# --------------------------------------------------------------------------- failing closed


def test_an_internal_error_is_a_rejection_not_an_exception(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(sql: str):
        raise RuntimeError("something unexpected: " + sql)

    monkeypatch.setattr(validator_module, "_validate", boom)
    result = validate("SELECT 1")
    assert not result.valid and result.sql is None
    assert result.errors == ["SQL could not be analysed."]
    assert "SELECT 1" not in result.errors[0]  # the message never echoes internals


def test_a_failed_reverification_blocks_the_query(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(validator_module, "_reverified", lambda sql: False)
    result = validate("SELECT id FROM orders")
    assert not result.valid and result.errors == ["The query could not be safely normalised."]


def test_scope_analysis_failure_rejects(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(statement):
        raise ValueError("cannot analyse")

    monkeypatch.setattr(validator_module, "traverse_scope", broken)
    bad("SELECT id FROM orders", "SQL could not be analysed.")


GARBAGE = [
    "\x00\x01\x02", "💥", "SELECT " + "a," * 3000 + "a FROM orders", "'" * 200, "--", "/*", "$$", "$a$ SELECT 1 $a$",
    "SELECT 1 FROM", "SELECT ;", "WITH", "WITH x AS () SELECT 1", "SELECT * FROM orders WHERE", "((((", "))))", "SELECT '\\'",
    "SELECT E'\\x'", "SELECT 1 /* /* nested */ */", "SELECT $1", "SELECT :name", "SELECT ?", "SELECT * FROM orders o o o",
]  # fmt: skip


@pytest.mark.parametrize("sql", GARBAGE)
def test_garbage_never_raises_and_never_returns_unsafe_sql(sql: str) -> None:
    result = validate(sql)
    assert isinstance(result, ValidationResult)
    if result.valid:
        assert_safe_output(result)
    else:
        assert result.sql is None and result.errors
