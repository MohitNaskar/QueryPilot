"""Auth tests: every test gets a signing key and no rate limiting (shared fixtures: tests/conftest.py)."""

import pytest


@pytest.fixture(autouse=True)
def _auth_settings(auth_settings: None) -> None:
    """The token and hashing tests need the signing key even when they use no client."""
