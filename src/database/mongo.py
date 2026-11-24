"""MongoDB client lifecycle.

One ``MongoClient`` instance per process, wired through ``core.container``
(added when a consumer needs it). It owns the driver connection; repositories
read ``.database`` and never construct a client themselves.
"""

from typing import Any

from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

from src.core.config import MongoSettings
from src.core.logging import get_logger

logger = get_logger(__name__)


class MongoClient:
    """Lazily-connected MongoDB client. Connect once at startup, disconnect at shutdown."""

    def __init__(self, settings: MongoSettings) -> None:
        self._settings = settings
        self._client: AsyncMongoClient[dict[str, Any]] | None = None

    async def connect(self) -> None:
        if self._client is not None:
            return
        client: AsyncMongoClient[dict[str, Any]] = AsyncMongoClient(self._settings.url)
        await client.admin.command("ping")
        self._client = client
        logger.info("mongo_connected", database=self._settings.database)

    async def disconnect(self) -> None:
        if self._client is None:
            return
        await self._client.close()
        self._client = None
        logger.info("mongo_disconnected")

    @property
    def database(self) -> AsyncDatabase[dict[str, Any]]:
        if self._client is None:
            raise RuntimeError("Mongo client is not connected. Call connect() first.")
        return self._client[self._settings.database]
