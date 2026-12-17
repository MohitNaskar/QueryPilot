"""Fixtures for the SQL security tests.

test_validator.py and test_policy.py are pure and need nothing. test_execute.py runs validated SQL against
real PostgreSQL and reuses the database fixtures of tests/db (provision, migrate, load the CSVs), with the
same skip guard: skipped when PostgreSQL is unreachable, a failure when REQUIRE_DB_TESTS=1.
"""

from tests.db.conftest import analytics_ready, settings  # noqa: F401  (fixtures shared with tests/db)
