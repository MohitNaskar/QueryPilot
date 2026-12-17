"""Each reference query in backend/data/test_questions.md returns its expected answer.

The queries run through the read-only role, exactly as generated SQL eventually will. Expected values
come from backend/data/expected_answers.json, which build_test_questions.py computes from the CSVs.
"""

from __future__ import annotations

import json
import re
from decimal import ROUND_HALF_UP, Decimal

import pytest
import sqlalchemy as sa

from app.database.connection import get_analytics_reader_engine
from tests.db.conftest import DATA_DIR

MARKDOWN = (DATA_DIR / "test_questions.md").read_text(encoding="utf-8")
BLOCKS = re.findall(r"```sql\n(.*?)```", MARKDOWN, re.S)
SHARED_CTE, QUERIES = BLOCKS[0].strip(), [block.strip().rstrip(";") for block in BLOCKS[1:]]
EXPECTED = json.loads((DATA_DIR / "expected_answers.json").read_text(encoding="utf-8"))
PLACES = {"money": Decimal("0.01"), "ratio": Decimal("0.0001")}


def full_sql(query: str) -> str:
    """Put the shared line_net CTE in front of a question's SQL."""
    if query.startswith("WITH "):
        return f"{SHARED_CTE},\n{query[len('WITH '):]}"
    return f"{SHARED_CTE}\n{query}"


def normalise(value, kind: str):
    if kind in PLACES:
        return Decimal(str(value)).quantize(PLACES[kind], rounding=ROUND_HALF_UP)
    if kind == "int":
        return int(value)
    return str(value)


def test_fifteen_questions_with_expected_answers() -> None:
    assert len(QUERIES) == len(EXPECTED) == 15


@pytest.mark.parametrize("number", range(1, 16))
def test_reference_query_returns_expected_answer(analytics_ready, number: int) -> None:
    expected = EXPECTED[number - 1]
    assert expected["number"] == number
    query = QUERIES[number - 1]
    if number == 1:
        query = query.replace("LIMIT 1", "")  # keep every category, then compare the first row below
    with get_analytics_reader_engine().connect() as connection:
        result = connection.execute(sa.text(full_sql(query)))
        assert list(result.keys()) == [c["name"] for c in expected["columns"]]
        rows = result.fetchall()

    kinds = [c["kind"] for c in expected["columns"]]
    actual = [[normalise(v, k) for v, k in zip(row, kinds)] for row in rows][: len(expected["rows"])]
    wanted = [[normalise(v, k) for v, k in zip(row, kinds)] for row in expected["rows"]]
    assert actual == wanted, expected["question"]
