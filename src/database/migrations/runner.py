"""Ordered, idempotent migration runner with a ``schema_migrations`` ledger.

Each migration is identified by a stable ``id`` and runs at most once. The
ledger doubles as an advisory lock: claiming a migration is one atomic
``find_one_and_update`` upsert, so two concurrent runners can't both execute
the same migration (the second one's "before" document is non-``None``, so
it backs off). A migration that raises has its claim released, so a later
run retries it instead of considering it permanently stuck.

This adapts the marker-document and advisory-lock idea documented for
Recruitment Service's migration runner (reference analysis §2), but uses a
single ledger collection rather than a flag per migration.
"""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from src.core.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class Migration:
    id: str
    run: Callable[[Any], Awaitable[None]]


class _LedgerCollection(Protocol):
    async def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None: ...

    async def find_one_and_update(
        self, query: dict[str, Any], update: dict[str, Any], *, upsert: bool
    ) -> dict[str, Any] | None: ...

    async def update_one(self, query: dict[str, Any], update: dict[str, Any]) -> None: ...

    async def delete_one(self, query: dict[str, Any]) -> None: ...


class _Database(Protocol):
    schema_migrations: _LedgerCollection


async def run_migrations(
    database: _Database, migrations: Sequence[Migration], *, dry_run: bool = False
) -> list[str]:
    """Run each migration not yet in the ledger, in the given order.

    Returns the ids actually applied (or, in dry-run mode, the ids that
    *would* be applied). Raises on the first failure, leaving every
    migration before it applied and every migration after it untouched.
    """
    applied: list[str] = []
    ledger = database.schema_migrations

    for migration in migrations:
        if dry_run:
            # A dry run must not claim anything — just report what is pending.
            if await ledger.find_one({"_id": migration.id}) is None:
                applied.append(migration.id)
            continue

        claimed_by_someone_else = await ledger.find_one_and_update(
            {"_id": migration.id},
            {"$setOnInsert": {"_id": migration.id, "status": "running", "started_at": _now()}},
            upsert=True,
        )
        if claimed_by_someone_else is not None:
            logger.info("migration_already_applied", id=migration.id)
            continue

        logger.info("migration_started", id=migration.id)
        try:
            await migration.run(database)
        except Exception:
            await ledger.delete_one({"_id": migration.id})  # release the claim; allow retry
            logger.error("migration_failed", id=migration.id)
            raise

        await ledger.update_one(
            {"_id": migration.id}, {"$set": {"status": "applied", "applied_at": _now()}}
        )
        logger.info("migration_applied", id=migration.id)
        applied.append(migration.id)

    return applied


def _now() -> datetime:
    return datetime.now(UTC)
