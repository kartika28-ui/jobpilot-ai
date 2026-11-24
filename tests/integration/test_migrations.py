import asyncio
import os
import uuid

import pytest
from pymongo import AsyncMongoClient

from src.database.migrations.runner import Migration, run_migrations

TEST_MONGO_URL = os.environ.get("MONGODB_TEST_URL", "mongodb://localhost:27018")


def test_migrations_apply_once_and_persist_across_runner_instances() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        try:
            await client.admin.command("ping")
        except Exception as exc:
            pytest.skip(f"MongoDB test server not reachable at {TEST_MONGO_URL}: {exc}")

        db_name = f"migrations_test_{uuid.uuid4().hex[:12]}"
        db = client[db_name]

        touched: list[str] = []

        async def seed_roles(database) -> None:
            touched.append("seed_roles")
            await database.roles.insert_one({"name": "candidate"})

        try:
            first_run = await run_migrations(db, [Migration(id="m001_seed_roles", run=seed_roles)])
            assert first_run == ["m001_seed_roles"]
            assert await db.roles.count_documents({}) == 1

            # Re-running (a fresh call, as a redeploy would do) must not
            # insert the role a second time.
            second_run = await run_migrations(db, [Migration(id="m001_seed_roles", run=seed_roles)])
            assert second_run == []
            assert touched == ["seed_roles"]
            assert await db.roles.count_documents({}) == 1

            ledger_doc = await db.schema_migrations.find_one({"_id": "m001_seed_roles"})
            assert ledger_doc is not None
            assert ledger_doc["status"] == "applied"
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())


def test_concurrent_runners_apply_a_migration_only_once() -> None:
    async def body() -> None:
        client: AsyncMongoClient = AsyncMongoClient(TEST_MONGO_URL, serverSelectionTimeoutMS=1000)
        try:
            await client.admin.command("ping")
        except Exception as exc:
            pytest.skip(f"MongoDB test server not reachable at {TEST_MONGO_URL}: {exc}")

        db_name = f"migrations_test_{uuid.uuid4().hex[:12]}"
        db = client[db_name]
        counter = {"n": 0}

        async def increment(database) -> None:
            counter["n"] += 1

        try:
            results = await asyncio.gather(
                run_migrations(db, [Migration(id="m002_once", run=increment)]),
                run_migrations(db, [Migration(id="m002_once", run=increment)]),
            )

            assert counter["n"] == 1
            assert sorted(r for result in results for r in result) == ["m002_once"]
        finally:
            await client.drop_database(db_name)
            await client.close()

    asyncio.run(body())
