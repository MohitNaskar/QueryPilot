"""Known validator limitations, tracked as strict xfails: each one passes the day the validator is fixed,
and strict mode then fails the run so the marker gets removed."""

from __future__ import annotations

import pytest

from app.security import validate


@pytest.mark.xfail(
    strict=True,
    reason=(
        "The whole-row-reference rule treats a bare name equal to a table name as the whole table, so an "
        "output alias such as COUNT(*) AS customers, used in ORDER BY, is flagged as reading every "
        "sensitive column of customers."
    ),
)
@pytest.mark.parametrize(
    "sql",
    [
        "SELECT country, COUNT(*) AS customers FROM customers GROUP BY country ORDER BY customers DESC",
        "SELECT category_id, COUNT(*) AS products FROM products GROUP BY category_id ORDER BY products DESC",
    ],
)
def test_an_output_alias_named_like_a_sensitive_table_needs_no_approval(sql: str) -> None:
    assert validate(sql).needs_approval is False
