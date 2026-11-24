import asyncio
import os
import uuid

import pytest
from pymongo.errors import PyMongoError

from src.core.config import MongoSettings
from src.database.mongo import MongoClient

TEST_MONGO_URL = os.environ.get("MONGODB_TEST_URL", "mongodb://localhost:27018")


def _settings() -> MongoSettings:
    return MongoSettings(url=TEST_MONGO_URL, database=f"test_{uuid.uuid4().hex[:12]}")


async def _connect_or_skip(client: MongoClient) -> None:
    try:
        await client.connect()
    except PyMongoError as exc:
        pytest.skip(f"MongoDB test server not reachable at {TEST_MONGO_URL}: {exc}")


def test_connect_then_database_returns_a_handle_for_the_configured_database() -> None:
    async def body() -> None:
        settings = _settings()
        client = MongoClient(settings)
        await _connect_or_skip(client)
        try:
            assert client.database.name == settings.database
            await client.database.command("ping")
        finally:
            await client.database.client.drop_database(settings.database)
            await client.disconnect()

    asyncio.run(body())


def test_database_before_connect_raises() -> None:
    async def body() -> None:
        client = MongoClient(_settings())

        with pytest.raises(RuntimeError, match="not connected"):
            _ = client.database

    asyncio.run(body())


def test_connect_is_idempotent() -> None:
    async def body() -> None:
        settings = _settings()
        client = MongoClient(settings)
        await _connect_or_skip(client)
        try:
            await client.connect()  # second call is a no-op
            await client.database.command("ping")
        finally:
            await client.database.client.drop_database(settings.database)
            await client.disconnect()

    asyncio.run(body())


def test_disconnect_before_connect_is_a_no_op() -> None:
    async def body() -> None:
        client = MongoClient(MongoSettings(url="mongodb://localhost:1", database="x"))
        await client.disconnect()

    asyncio.run(body())
