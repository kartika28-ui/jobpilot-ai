"""Password hashing (CLAUDE.md §19.3: Argon2 via ``pwdlib``).

One module-level hasher, configured for Argon2 only — no legacy scheme to
migrate from yet, so there is nothing else to list.
"""

from pwdlib import PasswordHash

_password_hash = PasswordHash.recommended()


def hash_password(plain_password: str) -> str:
    return _password_hash.hash(plain_password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return _password_hash.verify(plain_password, hashed_password)
