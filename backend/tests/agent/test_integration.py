"""Live test: real Gemini, real PostgreSQL. Skipped without a GOOGLE_API_KEY.

    GOOGLE_API_KEY=... pytest tests/agent/test_integration.py -v

It needs the Compose database (provisioned, migrated and loaded: see docs/database.md). Gemini's wording
varies from run to run, so the checks are about the answer, not the SQL text.
"""

from __future__ import annotations

import os
import uuid

import pytest

from app.core.config import settings

pytestmark = pytest.mark.skipif(
    not (os.getenv("GOOGLE_API_KEY") or settings.google_api_key.get_secret_value()), reason="No GOOGLE_API_KEY"
)

from app.services.query_service import run_agent  # noqa: E402  (importing it builds nothing until the first call)
from tests.db.test_reference_queries import EXPECTED  # noqa: E402
from tests.db.conftest import analytics_ready, settings as _settings  # noqa: E402,F401  (database fixtures)

# (question number, expected outcome). Q1 uses two CTEs with many joins so it always
# exceeds MAX_JOINS_BEFORE_APPROVAL and is correctly parked for review. Q3 and Q7 read
# several tables or a date, Q9 is a count with a condition, and Q15 needs
# products.cost_price so it must wait for approval due to sensitive columns.
QUESTIONS = [(1, "awaiting_approval"), (3, "answered"), (7, "answered"), (9, "answered"), (15, "awaiting_approval")]


def first_row_matches(expected_row: list[str], actual_row: dict) -> bool:
    """The expected answer's first value appears in the first returned row (text, or a number within 1%)."""
    values = list(actual_row.values())
    target = expected_row[0]
    try:
        number = float(target)
    except ValueError:
        return any(target in str(v) for v in values)
    return any(isinstance(v, (int, float)) and abs(v - number) <= 0.01 * max(abs(number), 1) for v in values)


@pytest.mark.parametrize("number,outcome", QUESTIONS, ids=[f"Q{n}-{o}" for n, o in QUESTIONS])
def test_real_gemini_answers_the_reference_question(analytics_ready, number, outcome) -> None:
    expected = EXPECTED[number - 1]
    state = run_agent(expected["question"], run_id=str(uuid.uuid4()), user_id=1)

    if outcome == "awaiting_approval":
        assert state["status"] == "awaiting_approval", (state["status"], state["error"])
        assert state["rows"] is None
        return

    assert state["status"] in ("success", "retried"), (state["status"], state["error"], state["attempts"])
    assert state["rows"] is not None and len(state["rows"]) > 0
    assert state["finding"] is not None
    assert first_row_matches(expected["rows"][0], state["rows"][0]), (expected["rows"][0], state["rows"][0])
    print(f"Q{number}: {state['status']}, {len(state['rows'])} rows (expected answer has {len(expected['rows'])}), {len(state['attempts'])} attempt(s)")
