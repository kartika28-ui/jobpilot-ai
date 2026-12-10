"""The storage interface every backend implements (CLAUDE.md §19.4).

A key is an opaque string the server generates; callers never derive one
from user input. Both backends below are keyed the same way, which is
what makes one contract test suite (``tests/support/storage_contract.py``)
provable against either of them.
"""

from typing import Protocol
from uuid import uuid4


class StorageBackend(Protocol):
    async def put(self, key: str, data: bytes) -> None: ...

    async def get(self, key: str) -> bytes: ...

    async def delete(self, key: str) -> None: ...

    async def exists(self, key: str) -> bool: ...


def generate_storage_key(prefix: str) -> str:
    return f"{prefix}/{uuid4().hex}"
