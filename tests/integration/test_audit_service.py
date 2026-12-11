import asyncio
import os
import uuid

import pytest
from pymongo import AsyncMongoClient
from pymongo.errors import PyMongoError

from src.repositories.audit_logs import AuditLogRepository
from src.schemas.audit import ActorType
from src.services.audit.service import AuditService

TEST_MONGO_URL = os.environ.get("MONGODB_TEST_URL", "mongodb://localhost:27018")


async def _ping_or_skip(client: AsyncMongoClient) -> None:
    try:
        await client.admin.command("ping")
    except PyMongoError as exc:
        pytest.skip(f"MongoDB test server not reachable at {TEST_MONGO_URL}: {exc}")


def test_record_called_twice_produces_two_distinct_stored_entries() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"audit_svc_{uuid.uuid4().hex[:12]}"
        try:
            service = AuditService(AuditLogRepository(client[db_name]))

            first = await service.record(
                actor_type=ActorType.CANDIDATE,
                actor_id="c1",
                candidate_id="c1",
                action="candidate.login",
            )
            second = await service.record(
                actor_type=ActorType.CANDIDATE,
                actor_id="c1",
                candidate_id="c1",
                action="candidate.login",
            )

            assert first.id != second.id
            stored_count = await client[db_name]["audit_logs"].count_documents(
                {"candidate_id": "c1", "action": "candidate.login"}
            )
            assert stored_count == 2
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())


def test_record_with_no_candidate_id_stores_correctly() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"audit_svc_{uuid.uuid4().hex[:12]}"
        try:
            service = AuditService(AuditLogRepository(client[db_name]))

            entry = await service.record(
                actor_type=ActorType.SYSTEM,
                actor_id=None,
                candidate_id=None,
                action="retention.swept",
                metadata={"deleted_count": 3},
            )

            assert entry.candidate_id is None
            stored = await client[db_name]["audit_logs"].find_one({"action": "retention.swept"})
            assert stored is not None
            assert stored["candidate_id"] is None
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())
