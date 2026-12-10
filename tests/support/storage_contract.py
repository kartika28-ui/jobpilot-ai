"""Assertions proven against every StorageBackend implementation.

Each function is written once, here, and run against both LocalStorage
(unit, no infra) and GridFSStorage (integration, real MongoDB) — that's
what makes "the GridFS backend passes the same contract test suite"
(roadmap F-07) a provable statement rather than a claim.
"""

import pytest

from src.core.exceptions import NotFoundError
from src.core.storage.protocol import StorageBackend


async def assert_put_then_get_roundtrips(backend: StorageBackend) -> None:
    await backend.put("a-key", b"hello world")
    assert await backend.get("a-key") == b"hello world"


async def assert_empty_content_roundtrips(backend: StorageBackend) -> None:
    await backend.put("empty-key", b"")
    assert await backend.get("empty-key") == b""
    assert await backend.exists("empty-key") is True


async def assert_delete_removes_the_key(backend: StorageBackend) -> None:
    await backend.put("to-delete", b"bye")
    await backend.delete("to-delete")
    assert await backend.exists("to-delete") is False


async def assert_put_overwrites_an_existing_key(backend: StorageBackend) -> None:
    await backend.put("overwrite-key", b"first")
    await backend.put("overwrite-key", b"second")
    assert await backend.get("overwrite-key") == b"second"


async def assert_missing_key_raises_not_found(backend: StorageBackend) -> None:
    with pytest.raises(NotFoundError):
        await backend.get("never-written")
    with pytest.raises(NotFoundError):
        await backend.delete("never-written")
