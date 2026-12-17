import time

from app.auth.hashing import dummy_hash, hash_password, verify_password


def test_correct_password_verifies() -> None:
    assert verify_password("Correct-horse-9", hash_password("Correct-horse-9")) is True


def test_wrong_password_does_not_verify() -> None:
    assert verify_password("Wrong-horse-9", hash_password("Correct-horse-9")) is False


def test_corrupt_hash_returns_false_without_raising() -> None:
    for corrupt in ("", "not-a-hash", "$argon2id$v=19$m=65536,t=2,p=2$broken", "x" * 500):
        assert verify_password("anything", corrupt) is False


def test_same_password_hashes_differently() -> None:
    first, second = hash_password("Correct-horse-9"), hash_password("Correct-horse-9")
    assert first != second  # random salt
    assert verify_password("Correct-horse-9", first) and verify_password("Correct-horse-9", second)


def test_hash_uses_argon2id_with_the_configured_cost() -> None:
    hashed = hash_password("Correct-horse-9")
    assert hashed.startswith("$argon2id$")
    assert "m=65536,t=2,p=2" in hashed
    assert "Correct-horse-9" not in hashed


def test_dummy_hash_costs_about_as_much_as_a_real_check() -> None:
    real = hash_password("Correct-horse-9")

    def timed(hashed: str) -> float:
        start = time.perf_counter()
        verify_password("Wrong-horse-9", hashed)
        return time.perf_counter() - start

    timed(real)  # warm up
    real_time, dummy_time = min(timed(real) for _ in range(3)), min(timed(dummy_hash()) for _ in range(3))
    assert 0.5 < dummy_time / real_time < 2.0
