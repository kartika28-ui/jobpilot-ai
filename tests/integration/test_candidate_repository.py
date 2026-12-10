import asyncio
import os
import uuid

import pytest
from pymongo import AsyncMongoClient
from pymongo.errors import PyMongoError

from src.core.exceptions import ConflictError
from src.database.index_registry import ensure_indexes
from src.repositories.candidates import CANDIDATE_INDEXES, CandidateRepository
from src.schemas.candidate import Role

TEST_MONGO_URL = os.environ.get("MONGODB_TEST_URL", "mongodb://localhost:27018")


async def _ping_or_skip(client: AsyncMongoClient) -> None:
    try:
        await client.admin.command("ping")
    except PyMongoError as exc:
        pytest.skip(f"MongoDB test server not reachable at {TEST_MONGO_URL}: {exc}")


def test_create_then_find_by_email_round_trips() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"candidates_{uuid.uuid4().hex[:12]}"
        try:
            repo = CandidateRepository(client[db_name])
            await ensure_indexes(client[db_name], CANDIDATE_INDEXES)

            created = await repo.create(
                email="Someone@Example.com", password_hash="hashed-value", role=Role.CANDIDATE
            )
            found = await repo.find_by_email("someone@example.com")

            assert found is not None
            assert found.id == created.id
            assert found.email_login == "someone@example.com"
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())


def test_duplicate_email_is_rejected_by_the_unique_index() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"candidates_{uuid.uuid4().hex[:12]}"
        try:
            repo = CandidateRepository(client[db_name])
            await ensure_indexes(client[db_name], CANDIDATE_INDEXES)
            await repo.create(email="dup@example.com", password_hash="h1", role=Role.CANDIDATE)

            with pytest.raises(ConflictError):
                await repo.create(email="dup@example.com", password_hash="h2", role=Role.CANDIDATE)
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())


def test_concurrent_create_with_the_same_email_produces_exactly_one_candidate() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"candidates_{uuid.uuid4().hex[:12]}"
        try:
            repo = CandidateRepository(client[db_name])
            await ensure_indexes(client[db_name], CANDIDATE_INDEXES)

            results = await asyncio.gather(
                *(
                    repo.create(
                        email="race@example.com", password_hash=f"h{i}", role=Role.CANDIDATE
                    )
                    for i in range(5)
                ),
                return_exceptions=True,
            )

            successes = [r for r in results if not isinstance(r, BaseException)]
            conflicts = [r for r in results if isinstance(r, ConflictError)]
            assert len(successes) == 1
            assert len(conflicts) == 4

            remaining = await client[db_name]["candidates"].count_documents(
                {"email_login": "race@example.com"}
            )
            assert remaining == 1
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())
