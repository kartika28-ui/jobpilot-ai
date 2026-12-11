import asyncio
import os
import uuid

import pytest
from pymongo import AsyncMongoClient
from pymongo.errors import PyMongoError

from src.database.index_registry import ensure_indexes
from src.repositories.audit_logs import AUDIT_LOG_INDEXES, AuditLogRepository
from src.schemas.audit import ActorType, AuditActor

TEST_MONGO_URL = os.environ.get("MONGODB_TEST_URL", "mongodb://localhost:27018")


async def _ping_or_skip(client: AsyncMongoClient) -> None:
    try:
        await client.admin.command("ping")
    except PyMongoError as exc:
        pytest.skip(f"MongoDB test server not reachable at {TEST_MONGO_URL}: {exc}")


def test_append_then_find_by_id_round_trips() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"audit_{uuid.uuid4().hex[:12]}"
        try:
            repo = AuditLogRepository(client[db_name])
            entry = await repo.append(
                actor=AuditActor(type=ActorType.CANDIDATE, id="candidate-1"),
                candidate_id="candidate-1",
                action="candidate.registered",
                entity=None,
                metadata={},
                request_id="req-123",
            )
            found = await repo.find_by_id(entry.id)
            assert found is not None
            assert found.action == "candidate.registered"
            assert found.request_id == "req-123"
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())


def test_append_with_no_candidate_id_succeeds() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"audit_{uuid.uuid4().hex[:12]}"
        try:
            repo = AuditLogRepository(client[db_name])
            entry = await repo.append(
                actor=AuditActor(type=ActorType.SYSTEM, id=None),
                candidate_id=None,
                action="retention.swept",
                entity=None,
                metadata={"deleted_count": 3},
                request_id=None,
            )
            found = await repo.find_by_id(entry.id)
            assert found is not None
            assert found.candidate_id is None
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())


def test_ttl_index_is_configured_for_one_year() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"audit_{uuid.uuid4().hex[:12]}"
        try:
            await ensure_indexes(client[db_name], AUDIT_LOG_INDEXES)
            indexes = await client[db_name]["audit_logs"].index_information()
            ttl_index = next(info for info in indexes.values() if "expireAfterSeconds" in info)
            assert ttl_index["expireAfterSeconds"] == 365 * 24 * 60 * 60
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())


def test_list_page_is_not_supported() -> None:
    # BaseRepository.list_page sorts and builds cursors on "created_at",
    # but audit entries are timestamped "at" (database-design.md §3.4).
    # Without this override, a caller gets a bare KeyError instead of a
    # clear signal that this method isn't meaningful here yet.
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"audit_{uuid.uuid4().hex[:12]}"
        try:
            repo = AuditLogRepository(client[db_name])
            await repo.append(
                actor=AuditActor(type=ActorType.SYSTEM, id=None),
                candidate_id=None,
                action="a",
                entity=None,
                metadata={},
                request_id=None,
            )

            with pytest.raises(NotImplementedError):
                await repo.list_page({})
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())
