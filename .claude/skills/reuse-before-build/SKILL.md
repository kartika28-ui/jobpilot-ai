---
name: reuse-before-build
description: >-
  Use before writing or optimizing any backend code in this repo — a new
  function, class, repository method, service method, endpoint, filter, or
  helper. Also use when a service file or function has grown large, when a
  MongoDB query is duplicated across repositories, or when adding a second
  repository/service that needs the same CRUD, pagination, or filter shape
  as an existing one.
---

# Reuse Before Build

Act as a **senior backend engineer** working on this MongoDB + FastAPI
codebase. Do not change business logic or existing API/DB contracts unless
the task requires it — only improve *how* the code achieves them, or add new
code that fits the existing layering.

## Discovery-Before-Generation (mandatory, run first)

Before writing a single line of new code:

1. **Search.** Grep `src/repositories/domain/` for methods touching the same
   collection or the same query shape (ownership filter, status filter,
   pagination, text search). Grep `src/services/<domain>/` for a method that
   already does the same orchestration. Check `src/repositories/utils.py`
   and `src/utils/` for an existing helper.
2. **List findings.** File, method name, what it returns, what filters it
   applies.
3. **Decide:**
   - Reusable as-is → call it.
   - Reusable with a new parameter → extend it, keep the exact behavior for
     existing callers.
   - Same *shape*, different collection → this is what `BaseRepository` /
     `MongoFilterBuilder` (below) are for — do not hand-roll another copy.
   - Genuinely new → say briefly why nothing fits, then build it.
4. **Only then** write the diff.

Skipping this step is how a repo ends up with five near-identical
`list_by_creator` methods, one per domain, each with a slightly different
bug.

## Project Layering (this repo)

```
src/
  core/
    filters/            # shared query-building — see MongoFilterBuilder below
      base.py
  repositories/
    base.py              # BaseRepository[T] — generic CRUD/pagination
    domain/
      profile_repository.py   # class ProfileRepository(BaseRepository[...])
  services/
    <domain>/
      <domain>_service.py     # orchestration only
      helpers.py               # or parsing.py / mapping.py — pure functions
                                # extracted out of the service class
  api/v1/<domain>/
    routes.py             # thin — no business logic
    dependencies.py       # DI getters from app.state
    schemas.py
```

Router → Service (+ Service helpers) → Repository (+ BaseRepository /
MongoFilterBuilder) → `AsyncDatabase`. Never let a route or a repository hold
business logic; never let a repository resolve its own database name (see
`CLAUDE.md` Multi-Tenancy rules if this repo gains tenant scoping).

## Base Repository Pattern

Every current repository (`ProfileRepository`, `InviteRepository`,
`SessionRepository`, …) hand-rolls the same three things: ObjectId parsing
with `try/except errors.InvalidId`, `_id → str` conversion on every returned
doc, and a skip/limit/count pagination pair. That duplication is exactly
what a base class is for.

```python
# src/repositories/base.py
from datetime import datetime, timezone
from typing import Any, Generic, Optional, TypeVar

from bson import ObjectId, errors
from pymongo.asynchronous.database import AsyncDatabase

T = TypeVar("T", bound=dict[str, Any])


class BaseRepository(Generic[T]):
    """Common MongoDB access patterns shared by every domain repository.

    Subclasses set `collection_name` and may override `_serialize` for
    domain-specific field shaping.
    """

    collection_name: str

    def __init__(self, db: AsyncDatabase):
        self.db = db
        self.collection = db[self.collection_name]

    @staticmethod
    def _to_object_id(raw_id: str) -> Optional[ObjectId]:
        try:
            return ObjectId(raw_id)
        except errors.InvalidId:
            return None

    def _serialize(self, doc: dict[str, Any]) -> dict[str, Any]:
        doc["_id"] = str(doc["_id"])
        return doc

    async def find_by_id(self, doc_id: str) -> Optional[dict[str, Any]]:
        object_id = self._to_object_id(doc_id)
        if object_id is None:
            return None
        doc = await self.collection.find_one({"_id": object_id})
        return self._serialize(doc) if doc else None

    async def paginate(
        self,
        query: dict[str, Any],
        *,
        skip: int = 0,
        limit: int = 10,
        sort_field: str = "created_at",
        sort_dir: int = -1,
    ) -> tuple[list[dict[str, Any]], int]:
        total = await self.collection.count_documents(query)
        cursor = (
            self.collection.find(query)
            .sort(sort_field, sort_dir)
            .skip(skip)
            .limit(limit)
        )
        docs = await cursor.to_list(limit)
        return [self._serialize(d) for d in docs], total

    async def soft_delete(
        self, doc_id: str, *, extra_match: Optional[dict[str, Any]] = None
    ) -> bool:
        object_id = self._to_object_id(doc_id)
        if object_id is None:
            return False
        match = {"_id": object_id, "status": "active", **(extra_match or {})}
        result = await self.collection.update_one(
            match,
            {"$set": {"status": "inactive", "updated_at": datetime.now(timezone.utc)}},
        )
        return result.modified_count > 0
```

A domain repository becomes an extension of it, not a rewrite:

```python
# src/repositories/domain/profile_repository.py
class ProfileRepository(BaseRepository[dict]):
    collection_name = "profiles"

    async def get_by_id(self, profile_id: str, admin_id: int | str):
        doc = await self.find_by_id(profile_id)
        return doc if doc and doc.get("created_by") == admin_id else None
```

**When to use inheritance vs. composition:** subclass `BaseRepository` when
the child *is* a MongoDB collection repository with the standard shape.
Compose (inject a helper) when the shared logic is a pure function with no
collection state — that's what `MongoFilterBuilder` and service helper
modules are for.

## Common Filter Class

`ProfileRepository.list_by_creator` builds an `$and` list of ownership,
status, search, department and role clauses by hand. That query-building
pattern — an owner clause plus optional case-insensitive regex clauses,
combined into a single `$and`/`$or` — repeats in every domain repository
that supports search + filters. Put it in `src/core/filters/`:

```python
# src/core/filters/base.py
import re
from typing import Any, Iterable, Optional


class MongoFilterBuilder:
    """Builds a MongoDB `$and` query from ownership + optional filters."""

    def __init__(self, owner_field: str, owner_value: Any):
        self._clauses: list[dict[str, Any]] = [{owner_field: owner_value}]

    def eq(self, field: str, value: Optional[Any]) -> "MongoFilterBuilder":
        if value is not None:
            self._clauses.append({field: value})
        return self

    def regex_any(
        self, value: Optional[str], fields: Iterable[str]
    ) -> "MongoFilterBuilder":
        """Case-insensitive match of `value` against any of `fields`."""
        if value:
            pattern = re.compile(re.escape(value.strip()), re.IGNORECASE)
            self._clauses.append({"$or": [{f: pattern} for f in fields]})
        return self

    def build(self) -> dict[str, Any]:
        return {"$and": self._clauses} if len(self._clauses) > 1 else self._clauses[0]
```

Usage inside a repository stays declarative — the filter shape is now a
one-time-written, everywhere-reused primitive instead of copy-pasted
`re.compile` blocks:

```python
query = (
    MongoFilterBuilder("created_by", admin_id)
    .eq("status", status_filter)
    .regex_any(search, ["name", "email"])
    .regex_any(department, ["extra_fields.Department", "extra_fields.department"])
    .build()
)
docs, total = await self.paginate(query, skip=skip, limit=limit)
```

Add a `SortSpec`/allowed-fields helper alongside it in the same module if a
second repository needs the same "restrict sort_by to an allow-list"
pattern seen in `list_by_creator` — do not re-inline the `_allowed` set
per repository.

## Splitting Long Functions and Classes

Thresholds for this codebase (guideline, not a hard lint rule):

- A function doing more than one clear thing (parse → validate → persist →
  report), or exceeding ~40 lines → extract the parsing/validation into a
  helper function.
- A service class exceeding ~250–300 lines, or mixing file-parsing logic
  with persistence orchestration (e.g. `ProfileService` at 631 lines mixing
  CSV/XLSX parsing with apprentice creation) → split into:
  - `services/<domain>/<domain>_service.py` — orchestration methods only,
    each calling repositories and helpers.
  - `services/<domain>/helpers.py` (or `parsing.py`, `mapping.py` if the
    helper set has a clear theme) — pure functions, no `self`, no I/O unless
    the whole point is I/O (e.g. a mapper that reads bytes and returns rows).

```python
# services/admin/helpers.py
def parse_upload_rows(file_data: bytes, filename: str) -> list[dict]: ...
def extract_name_email_extra(row: dict) -> tuple[str, str, dict]: ...

# services/admin/profile_service.py
from services.admin.helpers import parse_upload_rows, extract_name_email_extra

class ProfileService:
    async def create_apprentices_from_file(self, file_data, filename, admin_id):
        rows = parse_upload_rows(file_data, filename)
        for row in rows:
            name, email, extra = extract_name_email_extra(row)
            ...
```

Pure functions in `helpers.py` are trivially unit-testable without mocking
the repository — which is also why they must exist (see
`mandatory-feature-testing`).

## Checklist (apply before finishing any change)

- [ ] Ran the discovery search — no existing method silently duplicated
- [ ] New repository subclasses `BaseRepository` unless it has a concrete
      reason not to (state the reason if so)
- [ ] Query-building with ownership + optional filters goes through
      `MongoFilterBuilder`, not hand-rolled `$and`/regex blocks
- [ ] No function mixes parsing + validation + persistence in one body
      past ~40 lines — extracted to a helper
- [ ] No service file crosses ~300 lines without a `helpers.py` split
- [ ] Router has no business logic; repository has no business rules
- [ ] Existing callers' behavior is unchanged unless the task requires a
      breaking change (call this out explicitly)

## Common Mistakes

| Mistake | Fix |
|---|---|
| Copy-pasting `try: ObjectId(x) except errors.InvalidId` into a new repo method | Use `BaseRepository._to_object_id` / `find_by_id` |
| Hand-building another `$and` + regex filter list | Use `MongoFilterBuilder` |
| Adding a fourth 500+ line service file | Extract a `helpers.py` before adding more methods |
| Putting a MongoDB query inside a service method | Move it into the repository; service only orchestrates |
| Skipping the discovery search because "it's a small addition" | Small additions are exactly where duplication creeps in — search anyway |
