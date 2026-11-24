from collections.abc import Mapping
from typing import Any

import pytest

from src.database.migrations.runner import Migration, run_migrations


class _FakeLedgerCollection:
    """In-memory stand-in for the `schema_migrations` collection."""

    def __init__(self) -> None:
        self.docs: dict[str, dict[str, Any]] = {}

    async def find_one(self, query: Mapping[str, Any]) -> dict[str, Any] | None:
        return self.docs.get(query["_id"])

    async def find_one_and_update(
        self, query: Mapping[str, Any], update: Mapping[str, Any], *, upsert: bool
    ) -> dict[str, Any] | None:
        doc_id = query["_id"]
        existing = self.docs.get(doc_id)
        if existing is not None:
            return existing
        self.docs[doc_id] = dict(update["$setOnInsert"])
        return None  # "before" value: nothing existed, so this call claimed it

    async def update_one(self, query: Mapping[str, Any], update: Mapping[str, Any]) -> None:
        self.docs[query["_id"]].update(update["$set"])

    async def delete_one(self, query: Mapping[str, Any]) -> None:
        self.docs.pop(query["_id"], None)


class _FakeDatabase:
    def __init__(self) -> None:
        self.schema_migrations = _FakeLedgerCollection()
        self.touched: list[str] = []


def _migration(migration_id: str, *, fails: bool = False) -> Migration:
    async def run(database: _FakeDatabase) -> None:
        if fails:
            raise RuntimeError("boom")
        database.touched.append(migration_id)

    return Migration(id=migration_id, run=run)


async def test_runs_each_migration_once_in_order() -> None:
    db = _FakeDatabase()

    applied = await run_migrations(db, [_migration("m1"), _migration("m2")])

    assert applied == ["m1", "m2"]
    assert db.touched == ["m1", "m2"]
    assert db.schema_migrations.docs["m1"]["status"] == "applied"
    assert db.schema_migrations.docs["m2"]["status"] == "applied"


async def test_rerunning_is_a_no_op() -> None:
    db = _FakeDatabase()
    await run_migrations(db, [_migration("m1")])

    applied = await run_migrations(db, [_migration("m1")])

    assert applied == []
    assert db.touched == ["m1"]  # the body never ran a second time


async def test_dry_run_applies_nothing() -> None:
    db = _FakeDatabase()

    applied = await run_migrations(db, [_migration("m1")], dry_run=True)

    assert applied == ["m1"]
    assert db.touched == []
    assert db.schema_migrations.docs == {}


async def test_dry_run_excludes_already_applied_migrations() -> None:
    db = _FakeDatabase()
    await run_migrations(db, [_migration("m1")])

    applied = await run_migrations(db, [_migration("m1"), _migration("m2")], dry_run=True)

    assert applied == ["m2"]


async def test_failed_migration_releases_its_claim_and_raises() -> None:
    db = _FakeDatabase()

    with pytest.raises(RuntimeError, match="boom"):
        await run_migrations(db, [_migration("m1", fails=True)])

    assert "m1" not in db.schema_migrations.docs  # claim released, so it can retry


async def test_a_later_failure_does_not_undo_earlier_applied_migrations() -> None:
    db = _FakeDatabase()

    with pytest.raises(RuntimeError, match="boom"):
        await run_migrations(db, [_migration("m1"), _migration("m2", fails=True)])

    assert db.touched == ["m1"]
    assert db.schema_migrations.docs["m1"]["status"] == "applied"
    assert "m2" not in db.schema_migrations.docs
