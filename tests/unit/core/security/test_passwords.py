from src.core.security.passwords import hash_password, verify_password


def test_hash_is_not_the_plain_password() -> None:
    hashed = hash_password("correct horse battery staple")

    assert hashed != "correct horse battery staple"
    assert hashed.startswith("$argon2")


def test_verify_accepts_the_correct_password() -> None:
    hashed = hash_password("correct horse battery staple")

    assert verify_password("correct horse battery staple", hashed) is True


def test_verify_rejects_a_wrong_password() -> None:
    hashed = hash_password("correct horse battery staple")

    assert verify_password("wrong password", hashed) is False


def test_two_hashes_of_the_same_password_differ() -> None:
    # Argon2 salts every hash, so equal inputs must not produce equal output.
    first = hash_password("same password")
    second = hash_password("same password")

    assert first != second
