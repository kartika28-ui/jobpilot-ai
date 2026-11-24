import asyncio
import os
import uuid

import pytest
from pymongo import AsyncMongoClient

from src.database.index_registry import IndexSpec, ensure_indexes

TEST_MONGO_URL = os.environ.get("MONGODB_TEST_URL", "mongodb://localhost:27018")


def test_ensure_indexes_creates_declared_indexes() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        try:
            await client.admin.command("ping")
        except Exception as exc:
            pytest.skip(f"MongoDB test server not reachable at {TEST_MONGO_URL}: {exc}")

        db_name = f"idx_test_{uuid.uuid4().hex[:12]}"
        try:
            await ensure_indexes(
                client[db_name],
                {
                    "candidates": [
                        IndexSpec(keys=[("auth_subject", 1)], unique=True, name="ix_auth_subject")
                    ]
                },
            )

            names = {ix["name"] async for ix in await client[db_name]["candidates"].list_indexes()}
            assert "ix_auth_subject" in names
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())


def test_ensure_indexes_is_idempotent() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        try:
            await client.admin.command("ping")
        except Exception as exc:
            pytest.skip(f"MongoDB test server not reachable at {TEST_MONGO_URL}: {exc}")

        db_name = f"idx_test_{uuid.uuid4().hex[:12]}"
        registry = {
            "candidates": [
                IndexSpec(keys=[("auth_subject", 1)], unique=True, name="ix_auth_subject")
            ]
        }
        try:
            await ensure_indexes(client[db_name], registry)
            await ensure_indexes(client[db_name], registry)  # second run must not raise

            names = [ix["name"] async for ix in await client[db_name]["candidates"].list_indexes()]
            assert names.count("ix_auth_subject") == 1
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())


def test_ensure_indexes_creates_partial_unique_index() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        try:
            await client.admin.command("ping")
        except Exception as exc:
            pytest.skip(f"MongoDB test server not reachable at {TEST_MONGO_URL}: {exc}")

        db_name = f"idx_test_{uuid.uuid4().hex[:12]}"
        try:
            await ensure_indexes(
                client[db_name],
                {
                    "applications": [
                        IndexSpec(
                            keys=[("candidate_id", 1), ("job_id", 1)],
                            unique=True,
                            name="ix_live_application",
                            partial_filter_expression={"deleted": False},
                        )
                    ]
                },
            )

            indexes = {
                ix["name"]: ix async for ix in await client[db_name]["applications"].list_indexes()
            }
            assert indexes["ix_live_application"]["partialFilterExpression"] == {"deleted": False}
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())
