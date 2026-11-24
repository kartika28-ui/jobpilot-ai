import asyncio
import os
import uuid

import pytest
from pydantic import BaseModel
from pymongo import AsyncMongoClient

from src.repositories.base import OwnedRepository

TEST_MONGO_URL = os.environ.get("MONGODB_TEST_URL", "mongodb://localhost:27018")


class _ResumeDocument(BaseModel):
    id: str
    filename: str


def _repo(client, db_name) -> OwnedRepository[_ResumeDocument]:
    return OwnedRepository(client[db_name], "resume_documents", _ResumeDocument)


async def _ping_or_skip(client) -> None:
    try:
        await client.admin.command("ping")
    except Exception as exc:
        pytest.skip(f"MongoDB test server not reachable at {TEST_MONGO_URL}: {exc}")


def test_find_by_id_requires_matching_candidate_id() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"ownedrepo_{uuid.uuid4().hex[:12]}"
        try:
            inserted = await client[db_name]["resume_documents"].insert_one(
                {"candidate_id": "candidate-a", "filename": "resume.docx"}
            )
            repo = _repo(client, db_name)

            own = await repo.find_by_id("candidate-a", str(inserted.inserted_id))
            other = await repo.find_by_id("candidate-b", str(inserted.inserted_id))

            assert own is not None
            assert own.filename == "resume.docx"
            assert other is None  # another candidate's document is invisible, not an error
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())


def test_list_page_only_returns_the_calling_candidates_documents() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"ownedrepo_{uuid.uuid4().hex[:12]}"
        try:
            import datetime

            collection = client[db_name]["resume_documents"]
            now = datetime.datetime.now(datetime.UTC)
            await collection.insert_one(
                {"candidate_id": "candidate-a", "filename": "a1.docx", "created_at": now}
            )
            await collection.insert_one(
                {"candidate_id": "candidate-a", "filename": "a2.docx", "created_at": now}
            )
            await collection.insert_one(
                {"candidate_id": "candidate-b", "filename": "b1.docx", "created_at": now}
            )

            repo = _repo(client, db_name)
            page = await repo.list_page("candidate-a")

            assert {item.filename for item in page.items} == {"a1.docx", "a2.docx"}
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())


def test_list_page_merges_an_additional_query_with_the_owner_filter() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        await _ping_or_skip(client)
        db_name = f"ownedrepo_{uuid.uuid4().hex[:12]}"
        try:
            import datetime

            collection = client[db_name]["resume_documents"]
            now = datetime.datetime.now(datetime.UTC)
            await collection.insert_one(
                {
                    "candidate_id": "candidate-a",
                    "filename": "ready.docx",
                    "status": "ready",
                    "created_at": now,
                }
            )
            await collection.insert_one(
                {
                    "candidate_id": "candidate-a",
                    "filename": "pending.docx",
                    "status": "pending",
                    "created_at": now,
                }
            )

            repo = _repo(client, db_name)
            page = await repo.list_page("candidate-a", {"status": "ready"})

            assert [item.filename for item in page.items] == ["ready.docx"]
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())
