from pathlib import Path

import pytest

from src.core.exceptions import ValidationFailedError
from src.core.storage.local import LocalStorage
from tests.support.storage_contract import (
    assert_delete_removes_the_key,
    assert_empty_content_roundtrips,
    assert_missing_key_raises_not_found,
    assert_put_overwrites_an_existing_key,
    assert_put_then_get_roundtrips,
)


async def test_put_then_get_roundtrips(tmp_path: Path) -> None:
    backend = LocalStorage(root=str(tmp_path))
    await assert_put_then_get_roundtrips(backend)


async def test_empty_content_roundtrips(tmp_path: Path) -> None:
    backend = LocalStorage(root=str(tmp_path))
    await assert_empty_content_roundtrips(backend)


async def test_delete_removes_the_key(tmp_path: Path) -> None:
    backend = LocalStorage(root=str(tmp_path))
    await assert_delete_removes_the_key(backend)


async def test_put_overwrites_an_existing_key(tmp_path: Path) -> None:
    backend = LocalStorage(root=str(tmp_path))
    await assert_put_overwrites_an_existing_key(backend)


async def test_get_missing_key_raises_not_found(tmp_path: Path) -> None:
    backend = LocalStorage(root=str(tmp_path))
    await assert_missing_key_raises_not_found(backend)


@pytest.mark.parametrize("malicious_key", ["../escape.txt", "../../etc/passwd", "/etc/passwd"])
async def test_path_traversal_is_rejected_on_put(tmp_path: Path, malicious_key: str) -> None:
    backend = LocalStorage(root=str(tmp_path))
    with pytest.raises(ValidationFailedError):
        await backend.put(malicious_key, b"pwned")
    assert not (tmp_path.parent / "escape.txt").exists()


@pytest.mark.parametrize("malicious_key", ["../escape.txt", "../../etc/passwd", "/etc/passwd"])
async def test_path_traversal_is_rejected_on_get(tmp_path: Path, malicious_key: str) -> None:
    backend = LocalStorage(root=str(tmp_path))
    with pytest.raises(ValidationFailedError):
        await backend.get(malicious_key)


@pytest.mark.parametrize("malicious_key", ["../escape.txt", "../../etc/passwd", "/etc/passwd"])
async def test_path_traversal_is_rejected_on_delete(tmp_path: Path, malicious_key: str) -> None:
    backend = LocalStorage(root=str(tmp_path))
    with pytest.raises(ValidationFailedError):
        await backend.delete(malicious_key)


@pytest.mark.parametrize("malicious_key", ["../escape.txt", "../../etc/passwd", "/etc/passwd"])
async def test_path_traversal_is_rejected_on_exists(tmp_path: Path, malicious_key: str) -> None:
    backend = LocalStorage(root=str(tmp_path))
    with pytest.raises(ValidationFailedError):
        await backend.exists(malicious_key)


async def test_nested_key_creates_parent_directories(tmp_path: Path) -> None:
    backend = LocalStorage(root=str(tmp_path))
    await backend.put("candidates/abc/resume.docx", b"doc-bytes")
    assert await backend.get("candidates/abc/resume.docx") == b"doc-bytes"
