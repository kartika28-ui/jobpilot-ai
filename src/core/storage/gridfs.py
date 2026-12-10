"""MongoDB GridFS-backed storage (CLAUDE.md §19.4, decision D5).

Keyed by GridFS ``filename``, which is how the shared contract
(``tests/support/storage_contract.py``) stays identical to ``LocalStorage``:
both treat the key as the one addressable identity for a file, and this
backend never exposes GridFS's own revision concept.
"""

import io
from typing import Any

from gridfs import AsyncGridFSBucket
from gridfs.errors import NoFile
from pymongo.asynchronous.database import AsyncDatabase

from src.core.exceptions import NotFoundError


class GridFSStorage:
    def __init__(self, database: AsyncDatabase[dict[str, Any]], bucket_name: str = "fs") -> None:
        self._bucket = AsyncGridFSBucket(database, bucket_name=bucket_name)

    async def put(self, key: str, data: bytes) -> None:
        # GridFS keys an upload by (filename, new ObjectId) and never
        # overwrites in place. Without this, a second put() to the same key
        # leaves the first revision's bytes stranded until a delete() — put
        # must replace, the same way LocalStorage.put replaces a file.
        existing = await self._bucket.find({"filename": key}).to_list()
        existing_ids = [doc._id for doc in existing]
        await self._bucket.upload_from_stream(key, io.BytesIO(data))
        for file_id in existing_ids:
            await self._bucket.delete(file_id)

    async def get(self, key: str) -> bytes:
        try:
            stream = await self._bucket.open_download_stream_by_name(key)
        except NoFile as exc:
            raise NotFoundError(f"No stored file for key {key!r}.") from exc
        return await stream.read()

    async def delete(self, key: str) -> None:
        try:
            await self._bucket.delete_by_name(key)
        except NoFile as exc:
            raise NotFoundError(f"No stored file for key {key!r}.") from exc

    async def exists(self, key: str) -> bool:
        cursor = self._bucket.find({"filename": key}, limit=1)
        return len(await cursor.to_list()) > 0
