# F-09 Audit Service Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the backend an append-only audit trail (`AuditService.record()` over an `audit_logs` collection) for sensitive actions, and wire it into the one sensitive flow that already exists — F-06's register/login.

**Architecture:** A typed `AuditLogEntry` schema and `AuditLogRepository` (insert-only — no update or delete method exists on the class) back an `AuditService` that validates every metadata key against the project's existing PII deny-list before writing. `AuthService` gains an `AuditService` dependency and records `candidate.registered` / `candidate.login` on success.

**Tech Stack:** Same as the rest of the backend — pymongo async, pydantic. No new dependency.

**Spec:** `docs/implementation/implementation-roadmap.md` (task F-09), `docs/architecture/database-design.md` §3.4 (`audit_logs` collection and its indexes), `docs/architecture/security-design.md` §9 (what belongs in the audit trail), `CLAUDE.md` §19.11 (1-year retention).

## Global Constraints

- Writes are append-only: `AuditLogRepository` exposes no update or delete method (roadmap F-09 acceptance criteria).
- Every write carries `request_id` (roadmap F-09 acceptance criteria).
- Metadata contains no PII values (roadmap F-09 acceptance criteria; database-design.md §3.4 `metadata` field note).
- Audit logs are retained 1 year (CLAUDE.md §19.11).
- `src/core/` depends on nothing else in `src/` except `src/schemas/common.py` (project-structure.md dependency rules) — this plan does not touch `core/` except `core/logging.py` and `database/index_registry.py`, both already `core`/`database`-local changes.

## Review Focus

- Metadata containing a PII-like key (e.g. `"email"`) must be rejected by `AuditService.record()`, not silently stored.
- An audit entry for a system-level action (no specific candidate) must still record correctly with `candidate_id=None` — not every event is tied to one candidate.
- Two separate `record()` calls for the same candidate and action must each produce their own stored entry — nothing merges or overwrites an existing one.
- `request_id` must flow from the real HTTP request through to the stored document, not just in a unit test with a hand-built value.
- The TTL index must actually be configured for the 1-year retention from CLAUDE.md §19.11 — verified by inspecting the live index definition, not assumed from the code that built it.

---

## Task 1: Audit schema, repository and TTL index support

**Files:**
- Create: `src/schemas/audit.py`
- Create: `src/repositories/audit_logs.py`
- Modify: `src/database/index_registry.py` — add TTL support to `IndexSpec`/`safe_create_index`
- Modify: `src/core/logging.py` — export the existing private sensitivity check publicly
- Test: `tests/unit/core/test_logging.py` (add one test for the newly-public name)
- Test: `tests/unit/database/test_index_registry.py` (add TTL kwarg test)
- Test: `tests/integration/test_audit_log_repository.py`

**Interfaces:**
- Produces: `src/schemas/audit.py` — `ActorType` (`StrEnum`: `CANDIDATE`, `SYSTEM`, `ADMIN`); `AuditActor(BaseModel, frozen)` with `type: ActorType`, `id: str | None = None`; `AuditEntity(BaseModel, frozen)` with `kind: str`, `id: str`; `AuditLogEntry(BaseModel, frozen)` with `id: str`, `actor: AuditActor`, `candidate_id: str | None`, `action: str`, `entity: AuditEntity | None`, `metadata: dict[str, Any]`, `request_id: str | None`, `at: datetime`.
- Produces: `src/repositories/audit_logs.py` — `COLLECTION_NAME = "audit_logs"`; `AUDIT_LOG_INDEXES: IndexRegistry`; `AuditLogRepository(BaseRepository[AuditLogEntry])` with `__init__(self, database: AsyncDatabase[dict[str, Any]]) -> None` and `async def append(self, *, actor: AuditActor, candidate_id: str | None, action: str, entity: AuditEntity | None, metadata: dict[str, Any], request_id: str | None) -> AuditLogEntry`. No update or delete method exists on this class.
- Produces: `src/database/index_registry.py` — `IndexSpec` gains `expire_after_seconds: int | None = None`; `safe_create_index` passes `expireAfterSeconds` to `create_index` when it is set.
- Produces: `src/core/logging.py` — `is_sensitive_key(key: str) -> bool` (renamed from the current private `_is_sensitive`, same behaviour), added to `__all__`.

- [ ] **Step 1: Write the failing TTL-index test**

```python
# tests/unit/database/test_index_registry.py — add this test
async def test_safe_create_index_passes_expire_after_seconds():
    calls = {}

    class _FakeCollection:
        async def create_index(self, keys, **kwargs):
            calls.update(kwargs)
            return "ok"

    await safe_create_index(_FakeCollection(), IndexSpec(keys=[("at", 1)], name="ttl_at", expire_after_seconds=31536000))

    assert calls["expireAfterSeconds"] == 31536000
```

Read the existing file first for its exact fixture/import style and match it.

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/database/test_index_registry.py -v`
Expected: FAIL — `TypeError: IndexSpec.__init__() got an unexpected keyword argument 'expire_after_seconds'`

- [ ] **Step 3: Add `expire_after_seconds: int | None = None` to `IndexSpec` in `src/database/index_registry.py`, and extend `safe_create_index` to add `kwargs["expireAfterSeconds"] = spec.expire_after_seconds` when it is not `None`**

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/database/test_index_registry.py -v`
Expected: PASS

- [ ] **Step 5: Write the failing test for the renamed public sensitivity check**

```python
# tests/unit/core/test_logging.py — add this test
from src.core.logging import is_sensitive_key

def test_is_sensitive_key_flags_known_pii_keys():
    assert is_sensitive_key("email") is True
    assert is_sensitive_key("candidate_email") is True
    assert is_sensitive_key("job_title") is False
```

- [ ] **Step 6: Run test to verify it fails**

Run: `uv run pytest tests/unit/core/test_logging.py -v`
Expected: FAIL — `ImportError: cannot import name 'is_sensitive_key' from 'src.core.logging'`

- [ ] **Step 7: Rename `_is_sensitive` to `is_sensitive_key` in `src/core/logging.py`** (update its two call sites in the same file) **and add it to `__all__`**

- [ ] **Step 8: Run test to verify it passes**

Run: `uv run pytest tests/unit/core/test_logging.py -v`
Expected: PASS

- [ ] **Step 9: Write the failing repository round-trip test**

```python
# tests/integration/test_audit_log_repository.py
import asyncio, os, uuid
import pytest
from pymongo import AsyncMongoClient
from pymongo.errors import PyMongoError
from src.database.index_registry import ensure_indexes
from src.repositories.audit_logs import AUDIT_LOG_INDEXES, AuditLogRepository
from src.schemas.audit import ActorType, AuditActor

TEST_MONGO_URL = os.environ.get("MONGODB_TEST_URL", "mongodb://localhost:27018")

async def _ping_or_skip(client) -> None:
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
```

- [ ] **Step 10: Run test to verify it fails**

Run: `uv run pytest tests/integration/test_audit_log_repository.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'src.repositories.audit_logs'`

- [ ] **Step 11: Implement `src/schemas/audit.py` and `src/repositories/audit_logs.py`** per the Interfaces block above. Model `AuditLogRepository.append` on `src/repositories/candidates.py::CandidateRepository.create` (build the document dict with `datetime.now(UTC)` for `at`, `insert_one`, then `self._parse({**document, "_id": result.inserted_id})`).

- [ ] **Step 12: Run test to verify it passes**

Run: `uv run pytest tests/integration/test_audit_log_repository.py -v`
Expected: PASS

- [ ] **Step 13: Write the failing test for a system-level entry with no candidate (Review Focus #2)**

```python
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
```

- [ ] **Step 14: Run test to verify it passes**

Run: `uv run pytest tests/integration/test_audit_log_repository.py::test_append_with_no_candidate_id_succeeds -v`
Expected: PASS if Step 11's implementation already allows `candidate_id=None` and `actor.id=None` (it should, since both are typed `| None`) — if it fails, fix the implementation, not the test.

- [ ] **Step 15: Write the failing TTL-index-is-live test (Review Focus #5)**

```python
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
```

- [ ] **Step 16: Run test to verify it fails**

Run: `uv run pytest tests/integration/test_audit_log_repository.py::test_ttl_index_is_configured_for_one_year -v`
Expected: FAIL — `AUDIT_LOG_INDEXES` does not exist yet, or has no TTL spec

- [ ] **Step 17: Define `AUDIT_LOG_INDEXES` in `src/repositories/audit_logs.py`**: a compound index `(candidate_id, at desc)` named `by_candidate_at`, a compound index `(action, at desc)` named `by_action_at` (both per database-design.md §3.4), and a single-field index on `at` named `ttl_at` with `expire_after_seconds=365 * 24 * 60 * 60` (CLAUDE.md §19.11's 1-year retention, defined as a module constant `RETENTION_SECONDS`).

- [ ] **Step 18: Run test to verify it passes**

Run: `uv run pytest tests/integration/test_audit_log_repository.py -v`
Expected: PASS (all tests in the file)

- [ ] **Step 19: Run the full suite, lint and types**

Run: `uv run pytest tests/ -q && uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy src`
Expected: all green.

- [ ] **Step 20: Commit**

```bash
git add src/schemas/audit.py src/repositories/audit_logs.py src/database/index_registry.py src/core/logging.py tests/unit/core/test_logging.py tests/unit/database/test_index_registry.py tests/integration/test_audit_log_repository.py
git commit -m "feat: add audit log schema, repository and TTL index support (F-09)"
```

---

## Task 2: `AuditService.record()`

**Files:**
- Create: `src/services/audit/__init__.py`
- Create: `src/services/audit/service.py`
- Test: `tests/unit/services/audit/__init__.py` (empty, package marker)
- Test: `tests/unit/services/audit/test_service.py`

**Interfaces:**
- Consumes: `AuditLogRepository.append` (Task 1); `AuditActor`, `AuditEntity`, `AuditLogEntry`, `ActorType` (Task 1, `src/schemas/audit.py`); `is_sensitive_key` (Task 1, `src/core/logging.py`); `src.core.exceptions.ValidationFailedError`.
- Produces: `AuditService` (`src/services/audit/service.py`), `__init__(self, repository: AuditLogRepository) -> None`, `async def record(self, *, actor_type: ActorType, actor_id: str | None, candidate_id: str | None, action: str, entity: AuditEntity | None = None, metadata: dict[str, Any] | None = None, request_id: str | None = None) -> AuditLogEntry`. Raises `ValidationFailedError` if any key in `metadata` is sensitive per `is_sensitive_key`.

- [ ] **Step 1: Write the failing happy-path test**

```python
# tests/unit/services/audit/test_service.py
from datetime import UTC, datetime
import pytest
from src.schemas.audit import ActorType, AuditActor, AuditLogEntry
from src.services.audit.service import AuditService

class _FakeAuditLogRepository:
    def __init__(self) -> None:
        self.appended: list[dict] = []

    async def append(self, *, actor, candidate_id, action, entity, metadata, request_id) -> AuditLogEntry:
        self.appended.append(
            {"actor": actor, "candidate_id": candidate_id, "action": action, "entity": entity, "metadata": metadata, "request_id": request_id}
        )
        return AuditLogEntry(
            id="entry-1", actor=actor, candidate_id=candidate_id, action=action,
            entity=entity, metadata=metadata, request_id=request_id, at=datetime.now(UTC),
        )


async def test_record_appends_with_the_given_fields() -> None:
    repository = _FakeAuditLogRepository()
    service = AuditService(repository)

    entry = await service.record(
        actor_type=ActorType.CANDIDATE, actor_id="candidate-1", candidate_id="candidate-1",
        action="candidate.registered", request_id="req-1",
    )

    assert entry.action == "candidate.registered"
    assert repository.appended[0]["candidate_id"] == "candidate-1"
    assert repository.appended[0]["actor"] == AuditActor(type=ActorType.CANDIDATE, id="candidate-1")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/services/audit/test_service.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'src.services.audit'`

- [ ] **Step 3: Implement `AuditService` in `src/services/audit/service.py`** per the Interfaces block above. `record` builds an `AuditActor(type=actor_type, id=actor_id)`, defaults `metadata` to `{}` when `None`, and calls `self._repository.append(...)`.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/services/audit/test_service.py -v`
Expected: PASS

- [ ] **Step 5: Write the failing PII-rejection test (Review Focus #1)**

```python
async def test_record_rejects_a_sensitive_metadata_key() -> None:
    from src.core.exceptions import ValidationFailedError
    repository = _FakeAuditLogRepository()
    service = AuditService(repository)

    with pytest.raises(ValidationFailedError):
        await service.record(
            actor_type=ActorType.CANDIDATE, actor_id="candidate-1", candidate_id="candidate-1",
            action="candidate.login", metadata={"email": "someone@example.com"},
        )
```

- [ ] **Step 6: Run test to verify it fails**

Run: `uv run pytest tests/unit/services/audit/test_service.py -v`
Expected: FAIL — `Failed: DID NOT RAISE ValidationFailedError`

- [ ] **Step 7: In `AuditService.record`, before calling `append`, check every key in `metadata` with `is_sensitive_key`; raise `ValidationFailedError(f"Audit metadata key {key!r} may contain PII and is not allowed.")` on the first match**

- [ ] **Step 8: Run test to verify it passes**

Run: `uv run pytest tests/unit/services/audit/test_service.py -v`
Expected: PASS

- [ ] **Step 9: Write the failing concurrent-entries test (Review Focus #3)**

```python
async def test_two_record_calls_each_produce_their_own_entry() -> None:
    repository = _FakeAuditLogRepository()
    service = AuditService(repository)

    await service.record(actor_type=ActorType.CANDIDATE, actor_id="c1", candidate_id="c1", action="candidate.login")
    await service.record(actor_type=ActorType.CANDIDATE, actor_id="c1", candidate_id="c1", action="candidate.login")

    assert len(repository.appended) == 2
```

- [ ] **Step 10: Run test to verify it passes**

Run: `uv run pytest tests/unit/services/audit/test_service.py -v`
Expected: PASS without any further implementation change — `record` has no update path to collide with, it only ever calls `append`. If this fails, the bug is a hidden stateful shortcut in `record`; fix that, not the test.

- [ ] **Step 11: Run the full suite, lint and types**

Run: `uv run pytest tests/ -q && uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy src`
Expected: all green.

- [ ] **Step 12: Commit**

```bash
git add src/services/audit/ tests/unit/services/audit/
git commit -m "feat: add AuditService.record() with PII-key validation (F-09)"
```

---

## Task 3: Wire `AuditService` into F-06's register/login

**Files:**
- Modify: `src/services/auth/service.py`
- Modify: `src/api/v1/auth/routes.py`
- Modify: `src/main.py` — register `AUDIT_LOG_INDEXES` alongside `CANDIDATE_INDEXES` in the startup `ensure_indexes` call
- Modify: `tests/unit/services/auth/test_service.py` — update the `AuthService` fixture for the new constructor parameter
- Modify: `tests/integration/test_auth_http_flow.py` — add the audit-trail assertion

**Interfaces:**
- Consumes: `AuditService.record` (Task 2); `ActorType` (Task 1).
- Produces: `AuthService.__init__(self, repository: CandidateRepository, settings: AuthSettings, login_rate_limiter: FixedWindowRateLimiter, audit_service: AuditService) -> None` (adds the fourth parameter to the existing class in `src/services/auth/service.py`). `register` and `login` gain an optional `request_id: str | None = None` keyword parameter, forwarded to the audit call.

- [ ] **Step 1: Update the failing unit test fixtures first**

In `tests/unit/services/auth/test_service.py`, add a `_FakeAuditService` (records calls in a list, returns `None`) and pass it as the fourth argument everywhere `AuthService(...)` is constructed. This alone should make every existing test in the file fail on construction.

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/services/auth/test_service.py -v`
Expected: FAIL — `TypeError: AuthService.__init__() takes 4 positional arguments but 5 were given` (or similar — the class doesn't accept the new argument yet)

- [ ] **Step 3: Add the `audit_service: AuditService` parameter to `AuthService.__init__` in `src/services/auth/service.py`, storing it as `self._audit_service`. Do not call it yet.**

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/services/auth/test_service.py -v`
Expected: PASS (construction succeeds; no behaviour changed yet)

- [ ] **Step 5: Write the failing test asserting `register` records an audit entry**

```python
async def test_register_records_an_audit_entry(service: AuthService) -> None:
    await service.register(email="allowed@example.com", password="correct horse battery", request_id="req-42")

    assert service._audit_service.recorded[0]["action"] == "candidate.registered"
    assert service._audit_service.recorded[0]["request_id"] == "req-42"
    assert "email" not in service._audit_service.recorded[0].get("metadata", {})
```

Give `_FakeAuditService` a `recorded: list[dict]` attribute and a `record(self, **kwargs)` that appends `kwargs` to it and returns `None`, so this test can read what `AuthService` actually passed.

- [ ] **Step 6: Run test to verify it fails**

Run: `uv run pytest tests/unit/services/auth/test_service.py::test_register_records_an_audit_entry -v`
Expected: FAIL — `IndexError: list index out of range` (nothing was recorded)

- [ ] **Step 7: In `AuthService.register`, after a successful `self._repository.create(...)`, call `await self._audit_service.record(actor_type=ActorType.CANDIDATE, actor_id=candidate.id, candidate_id=candidate.id, action="candidate.registered", request_id=request_id)` before returning the token.** Do the same shape of call with `action="candidate.login"` in `login`, after a successful password check, before returning the token. Add `request_id: str | None = None` to both method signatures.

- [ ] **Step 8: Run test to verify it passes**

Run: `uv run pytest tests/unit/services/auth/test_service.py -v`
Expected: PASS (all tests in the file, including the pre-existing ones)

- [ ] **Step 9: Write the failing end-to-end test proving `request_id` flows from a real HTTP request (Review Focus #4)**

Add to `tests/integration/test_auth_http_flow.py`, inside `test_register_then_login_then_wrong_password`'s existing `async with` block, right after the successful `register_response` assertion:

```python
audit_count = await client[db_name]["audit_logs"].count_documents(
    {"action": "candidate.registered", "candidate_id": {"$exists": True}}
)
assert audit_count == 1
recorded = await client[db_name]["audit_logs"].find_one({"action": "candidate.registered"})
assert recorded["request_id"] == register_response.headers["X-Request-ID"]
```

(`client` here is the `AsyncMongoClient` already created at the top of that test's `body()`; reuse it rather than opening a second connection.)

- [ ] **Step 10: Run test to verify it fails**

Run: `uv run pytest tests/integration/test_auth_http_flow.py::test_register_then_login_then_wrong_password -v`
Expected: FAIL — `assert 0 == 1` (the route doesn't construct or pass an `AuditService` yet, or doesn't forward `request_id`)

- [ ] **Step 11: In `src/api/v1/auth/routes.py`'s `_auth_service(request)` factory, construct `AuditLogRepository(container.mongo.database)` and `AuditService(audit_repository)`, and pass both into `AuthService(...)` as the fourth argument. In `register` and `login`, pass `request_id=request.state.request_id` through to the service call.**

- [ ] **Step 12: Run test to verify it passes**

Run: `uv run pytest tests/integration/test_auth_http_flow.py -v`
Expected: PASS (all tests in the file)

- [ ] **Step 13: Wire the index registry into startup**

In `src/main.py`'s `_lifespan`, change the single `ensure_indexes(container.mongo.database, CANDIDATE_INDEXES)` call to also create `AUDIT_LOG_INDEXES` — either a second `ensure_indexes` call, or merge both registries into one dict passed in a single call. Either is fine; pick the one that reads more plainly next to the existing line.

- [ ] **Step 14: Run the full suite, lint and types**

Run: `uv run pytest tests/ -q && uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy src`
Expected: all green.

- [ ] **Step 15: Commit**

```bash
git add src/services/auth/service.py src/api/v1/auth/routes.py src/main.py tests/unit/services/auth/test_service.py tests/integration/test_auth_http_flow.py
git commit -m "feat: record candidate.registered / candidate.login audit events (F-09)"
```
