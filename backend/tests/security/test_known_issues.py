"""Regression tests for previously-known validator false positives."""

from __future__ import annotations

import pytest

from app.security import validate


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT country, COUNT(*) AS customers FROM customers GROUP BY country ORDER BY customers DESC",
        "SELECT category_id, COUNT(*) AS products FROM products GROUP BY category_id ORDER BY products DESC",
    ],
)
def test_an_output_alias_named_like_a_sensitive_table_needs_no_approval(sql: str) -> None:
    assert validate(sql).needs_approval is False
