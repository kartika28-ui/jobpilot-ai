import asyncio
import os
import uuid

import pytest
from pymongo import AsyncMongoClient
from pymongo.errors import PyMongoError

from src.core.storage.gridfs import GridFSStorage
from tests.support.storage_contract import (
    assert_delete_removes_the_key,
    assert_empty_content_roundtrips,
    assert_missing_key_raises_not_found,
    assert_put_overwrites_an_existing_key,
    assert_put_then_get_roundtrips,
)

TEST_MONGO_URL = os.environ.get("MONGODB_TEST_URL", "mongodb://localhost:27018")


async def _ping_or_skip(client: AsyncMongoClient) -> None:
    try:
        await client.admin.command("ping")
    except PyMongoError as exc:
        pytest.skip(f"MongoDB test server not reachable at {TEST_MONGO_URL}: {exc}")


def test_put_then_get_roundtrips() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"gridfs_{uuid.uuid4().hex[:12]}"
        try:
            backend = GridFSStorage(client[db_name])
            await assert_put_then_get_roundtrips(backend)
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())


def test_empty_content_roundtrips() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"gridfs_{uuid.uuid4().hex[:12]}"
        try:
            backend = GridFSStorage(client[db_name])
            await assert_empty_content_roundtrips(backend)
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())


def test_delete_removes_the_key() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"gridfs_{uuid.uuid4().hex[:12]}"
        try:
            backend = GridFSStorage(client[db_name])
            await assert_delete_removes_the_key(backend)
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())


def test_missing_key_raises_not_found() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"gridfs_{uuid.uuid4().hex[:12]}"
        try:
            backend = GridFSStorage(client[db_name])
            await assert_missing_key_raises_not_found(backend)
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())


def test_put_overwrites_an_existing_key() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"gridfs_{uuid.uuid4().hex[:12]}"
        try:
            backend = GridFSStorage(client[db_name])
            await assert_put_overwrites_an_existing_key(backend)
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())


def test_put_overwriting_an_existing_key_leaves_no_stale_revision() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"gridfs_{uuid.uuid4().hex[:12]}"
        try:
            backend = GridFSStorage(client[db_name])
            await backend.put("overwrite-key", b"first")
            await backend.put("overwrite-key", b"second")

            assert await backend.get("overwrite-key") == b"second"
            remaining = await client[db_name]["fs.files"].count_documents(
                {"filename": "overwrite-key"}
            )
            assert remaining == 1
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())


def test_content_larger_than_one_chunk_roundtrips() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"gridfs_{uuid.uuid4().hex[:12]}"
        try:
            backend = GridFSStorage(client[db_name])
            large_content = os.urandom(300 * 1024)  # > the 255 KiB default chunk size
            await backend.put("large-file", large_content)
            assert await backend.get("large-file") == large_content
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())
