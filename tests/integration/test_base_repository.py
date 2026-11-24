import asyncio
import os
import uuid

import pytest
from pydantic import BaseModel
from pymongo import AsyncMongoClient

from src.core.exceptions import ValidationFailedError
from src.repositories.base import MAX_PAGE_SIZE, BaseRepository

TEST_MONGO_URL = os.environ.get("MONGODB_TEST_URL", "mongodb://localhost:27018")


class _Note(BaseModel):
    id: str
    title: str


def _repo(client, db_name) -> BaseRepository[_Note]:
    return BaseRepository(client[db_name], "notes", _Note)


async def _ping_or_skip(client) -> None:
    try:
        await client.admin.command("ping")
    except Exception as exc:
        pytest.skip(f"MongoDB test server not reachable at {TEST_MONGO_URL}: {exc}")


def test_find_by_id_returns_the_parsed_model() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"baserepo_{uuid.uuid4().hex[:12]}"
        try:
            repo = _repo(client, db_name)
            inserted = await client[db_name]["notes"].insert_one({"title": "hello"})

            found = await repo.find_by_id(str(inserted.inserted_id))

            assert found is not None
            assert found.title == "hello"
            assert found.id == str(inserted.inserted_id)
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())


def test_find_by_id_returns_none_for_missing_document() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"baserepo_{uuid.uuid4().hex[:12]}"
        try:
            repo = _repo(client, db_name)
            from bson import ObjectId

            assert await repo.find_by_id(str(ObjectId())) is None
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())


def test_find_by_id_returns_none_for_malformed_id() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"baserepo_{uuid.uuid4().hex[:12]}"
        try:
            repo = _repo(client, db_name)
            assert await repo.find_by_id("not-an-object-id") is None
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())


def test_list_page_orders_newest_first_and_paginates() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"baserepo_{uuid.uuid4().hex[:12]}"
        try:
            collection = client[db_name]["notes"]
            import datetime

            base = datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC)
            for i in range(5):
                await collection.insert_one(
                    {"title": f"note-{i}", "created_at": base + datetime.timedelta(minutes=i)}
                )

            repo = _repo(client, db_name)
            first_page = await repo.list_page({}, limit=2)
            assert [item.title for item in first_page.items] == ["note-4", "note-3"]
            assert first_page.has_more is True
            assert first_page.next_cursor is not None

            second_page = await repo.list_page({}, limit=2, cursor=first_page.next_cursor)
            assert [item.title for item in second_page.items] == ["note-2", "note-1"]
            assert second_page.has_more is True

            third_page = await repo.list_page({}, limit=2, cursor=second_page.next_cursor)
            assert [item.title for item in third_page.items] == ["note-0"]
            assert third_page.has_more is False
            assert third_page.next_cursor is None
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())


def test_list_page_breaks_ties_on_id() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"baserepo_{uuid.uuid4().hex[:12]}"
        try:
            collection = client[db_name]["notes"]
            import datetime

            same_time = datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC)
            for i in range(4):
                await collection.insert_one({"title": f"tie-{i}", "created_at": same_time})

            repo = _repo(client, db_name)
            first_page = await repo.list_page({}, limit=2)
            second_page = await repo.list_page({}, limit=2, cursor=first_page.next_cursor)

            first_ids = {item.id for item in first_page.items}
            second_ids = {item.id for item in second_page.items}
            assert first_ids.isdisjoint(second_ids)  # no duplicate across pages
            assert len(first_ids) == 2
            assert len(second_ids) == 2
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())


def test_list_page_rejects_limit_out_of_range() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"baserepo_{uuid.uuid4().hex[:12]}"
        try:
            repo = _repo(client, db_name)
            with pytest.raises(ValidationFailedError):
                await repo.list_page({}, limit=0)
            with pytest.raises(ValidationFailedError):
                await repo.list_page({}, limit=MAX_PAGE_SIZE + 1)
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())


def test_list_page_rejects_tampered_cursor() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"baserepo_{uuid.uuid4().hex[:12]}"
        try:
            repo = _repo(client, db_name)
            with pytest.raises(ValidationFailedError):
                await repo.list_page({}, cursor="not-a-real-cursor")
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())
