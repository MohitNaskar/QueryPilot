"""Password hashing with Argon2id. Plain passwords are never stored, logged or returned."""

from __future__ import annotations

from functools import lru_cache

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

# Argon2id is the default type of PasswordHasher.
_hasher = PasswordHasher(time_cost=2, memory_cost=65536, parallelism=2, hash_len=32, salt_len=16)


def hash_password(plain: str) -> str:
    return _hasher.hash(plain)


@lru_cache
def dummy_hash() -> str:
    """A valid hash of a random value, verified when the account does not exist.

    Verifying against it costs the same as a real check, so a login attempt takes about the same time
    whether or not the email is registered.
    """
    return _hasher.hash("not-a-real-password-" + "x" * 16)


def verify_password(plain: str, hashed: str) -> bool:
    """True only for a matching password. A wrong password or a corrupt hash both return False."""
    try:
        return _hasher.verify(hashed, plain)
    except (VerificationError, InvalidHashError):
        return False
    except Exception:  # never let a malformed value turn into a 500 or reveal why
        return False
