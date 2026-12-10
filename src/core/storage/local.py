"""Filesystem-backed storage, for fast, infra-free tests and local use."""

import asyncio
from pathlib import Path

from src.core.exceptions import NotFoundError, ValidationFailedError


class LocalStorage:
    def __init__(self, root: str) -> None:
        self._root = Path(root).resolve()

    def _path_for(self, key: str) -> Path:
        resolved = (self._root / key).resolve()
        if not resolved.is_relative_to(self._root):
            raise ValidationFailedError(f"Key {key!r} resolves outside the storage root.")
        return resolved

    async def _existing_path_for(self, key: str) -> Path:
        path = self._path_for(key)
        if not await asyncio.to_thread(path.is_file):
            raise NotFoundError(f"No stored file for key {key!r}.")
        return path

    async def put(self, key: str, data: bytes) -> None:
        path = self._path_for(key)
        await asyncio.to_thread(path.parent.mkdir, parents=True, exist_ok=True)
        await asyncio.to_thread(path.write_bytes, data)

    async def get(self, key: str) -> bytes:
        path = await self._existing_path_for(key)
        return await asyncio.to_thread(path.read_bytes)

    async def delete(self, key: str) -> None:
        path = await self._existing_path_for(key)
        await asyncio.to_thread(path.unlink)

    async def exists(self, key: str) -> bool:
        path = self._path_for(key)
        return await asyncio.to_thread(path.is_file)
