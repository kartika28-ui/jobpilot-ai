# F-08 Celery App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the backend a Celery app configured for reliable background execution — the queues, retry/limit settings and per-child async bridge the rest of the system will dispatch work through — and prove it end-to-end with a real worker process against a real broker, per decision D6's "decide the broker when this task actually needs one."

**Architecture:** `src/tasks/celery_app.py` builds one `Celery` instance from `CelerySettings`, with `task_acks_late`, `worker_prefetch_multiplier=1`, a broker visibility timeout, per-task time limits and `worker_max_memory_per_child` — the hardening decisions `technical-decisions.md` R5 and the Recruitment Service lessons in `CLAUDE.md` §16 call for. A `worker_process_init` signal creates one asyncio event loop per forked child, reused by every task in that child through a `run_async()` helper, so async task bodies don't pay for a new loop (and new DB connections) on every call.

**Tech Stack:** `celery[redis]>=5.7` (the `redis` extra also installs the `redis` Python client, which talks the same wire protocol to Valkey — no Valkey-specific client needed). Broker/backend: **Valkey** (`valkey/valkey:8-alpine`), per the user's explicit preference for an unambiguously open-source (BSD-3-Clause) option over Redis's post-2024 dual license. Connection URLs still use the `redis://` scheme, since Valkey is wire-compatible.

**Spec:** `docs/implementation/implementation-roadmap.md` (task F-08), `docs/implementation/technical-decisions.md` (decision D6, recommendation R5), `docs/architecture/agent-architecture.md` §5 (the four named queues: `documents`, `ai`, `discovery`, `integrations`), `CLAUDE.md` §19.5 (orchestration) and §16 / the Recruitment Service reference analysis (`docs/implementation/recruitment-service-reference-analysis.md` §6, "Celery worker lifecycle" and "Document Status When A Worker Dies" lessons).

## Global Constraints

- The broker technology was not fixed in advance (CLAUDE.md §19.5); this task is where it's decided — Valkey, open-source, zero cost to self-host.
- No `os.getenv` outside `core/config/` (project-wide convention already enforced elsewhere in this repo).
- Settings are documented in `.env.example` (roadmap F-08 acceptance criteria).
- A sample task runs end-to-end against the chosen broker, and the time limit raises `SoftTimeLimitExceeded` (roadmap F-08 acceptance criteria) — both against the *real* broker, not a mock.
- Initialise per-process resources in `worker_process_init`, never `worker_init` (recruitment-service-reference-analysis.md §6 — `worker_init` fires once in the parent before forking, so anything stateful set up there is invisible to the actual worker children).
- Strict TDD: a failing test is written and run before any implementation line (superpowers:test-driven-development).

## Review Focus

- An exception raised inside an async task body must surface as a real Celery `FAILURE` result the caller can inspect — the `run_async` bridge must not swallow it or hang.
- The soft time limit must actually interrupt a task that's blocked on `await asyncio.sleep(...)`, not just a synchronous `time.sleep(...)` — Celery's soft-kill mechanism and an event loop can interact in surprising ways.
- Every new setting (broker URL, result backend URL, time limits, memory cap, visibility timeout) must be documented in `.env.example`, not just given a code default — someone deploying this needs to see every knob without reading source.
- Broker and backend URLs must come from configuration in every code path, including the one the final integration test's worker subprocess uses — a hardcoded fallback anywhere would defeat decision D6.
- `worker_max_memory_per_child` and the time limits must have sane, non-zero defaults, so a worker started with no `.env` overrides still can't run one task unbounded on a single local machine.

---

## Task 1: `CelerySettings` and the Valkey infrastructure

**Files:**
- Modify: `src/core/config/settings.py` — add `CelerySettings`; add `celery` field to `Settings`/`get_settings()`.
- Modify: `src/core/config/__init__.py` — export `CelerySettings`.
- Modify: `docker-compose.infra.yml` — add a `valkey` service.
- Modify: `.env.example` — document every new `CELERY_*` setting.
- Test: `tests/unit/core/test_celery_settings.py`

**Interfaces:**
- Produces: `CelerySettings` (`_Section`, env prefix `CELERY_`) with fields `broker_url: str = "redis://localhost:6379/0"`, `result_backend_url: str = "redis://localhost:6379/1"`, `task_time_limit_seconds: int = 300`, `task_soft_time_limit_seconds: int = 240`, `broker_visibility_timeout_seconds: int = 3600`, `worker_max_memory_per_child_kb: int = 200_000`. `Settings.celery: CelerySettings`.

- [ ] **Step 1: Write the failing settings test**

```python
# tests/unit/core/test_celery_settings.py
import pytest
from src.core.config import CelerySettings, get_settings

@pytest.fixture(autouse=True)
def _fresh_settings() -> None:
    get_settings.cache_clear()

def test_defaults_point_at_local_valkey(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("CELERY_BROKER_URL", "CELERY_RESULT_BACKEND_URL"):
        monkeypatch.delenv(key, raising=False)
    settings = CelerySettings(_env_file=None)  # type: ignore[call-arg]
    assert settings.broker_url == "redis://localhost:6379/0"
    assert settings.result_backend_url == "redis://localhost:6379/1"
    assert settings.task_time_limit_seconds == 300
    assert settings.task_soft_time_limit_seconds == 240
    assert settings.worker_max_memory_per_child_kb == 200_000

def test_get_settings_exposes_celery_section() -> None:
    assert isinstance(get_settings().celery, CelerySettings)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/core/test_celery_settings.py -v`
Expected: FAIL — `ImportError: cannot import name 'CelerySettings' from 'src.core.config'`

- [ ] **Step 3: Implement `CelerySettings` in `src/core/config/settings.py`, following the existing `_Section` pattern exactly (frozen, `env_file=".env"`, `extra="ignore"`); wire into `Settings`/`get_settings()`; export from `src/core/config/__init__.py`**

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/core/test_celery_settings.py -v`
Expected: PASS

- [ ] **Step 5: Add the `valkey` service to `docker-compose.infra.yml`**

```yaml
  valkey:
    image: valkey/valkey:8-alpine
    restart: unless-stopped
    ports:
      - "6380:6379"
```

Remove the file's current comment block explaining that no Celery broker is provisioned yet (it refers to this exact task); replace it with a short note that `valkey` is the Celery broker and result backend (both `redis://localhost:6380/...` — Valkey is wire-compatible with the `redis://` scheme).

- [ ] **Step 6: Document every new setting in `.env.example`**

```text
# Celery (F-08). Valkey (open-source, Redis-protocol-compatible) is the
# broker and result backend; connection URLs still use redis:// since the
# protocol is unchanged. docker-compose.infra.yml exposes it on 6380.
CELERY_BROKER_URL=redis://localhost:6380/0
CELERY_RESULT_BACKEND_URL=redis://localhost:6380/1
CELERY_TASK_TIME_LIMIT_SECONDS=300
CELERY_TASK_SOFT_TIME_LIMIT_SECONDS=240
CELERY_BROKER_VISIBILITY_TIMEOUT_SECONDS=3600
CELERY_WORKER_MAX_MEMORY_PER_CHILD_KB=200000
```

Add the same four lines (with the real `6380` port) to the project's own `.env` so the integration tests in Tasks 2 and 3 can actually reach Valkey.

- [ ] **Step 7: Start the new infra and confirm Valkey is reachable**

Run: `docker compose -f docker-compose.infra.yml up -d valkey && docker ps --filter name=valkey`
Expected: a running `valkey/valkey:8-alpine` container publishing `6380/tcp`. (If an old, unrelated `redis:7-alpine` container from before this decision is still running on the same port, stop and remove it first — it is not part of this project's compose file any more.)

- [ ] **Step 8: Run the full suite, lint and types**

Run: `uv run pytest tests/ -q && uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy src`
Expected: all green, no new warnings.

- [ ] **Step 9: Commit**

```bash
git add src/core/config/settings.py src/core/config/__init__.py docker-compose.infra.yml .env.example tests/unit/core/test_celery_settings.py
git commit -m "feat: add Celery settings and the Valkey broker/backend infra (F-08)"
```

---

## Task 2: `celery_app.py` — hardened Celery instance and the per-child async bridge

**Files:**
- Create: `src/tasks/__init__.py`
- Create: `src/tasks/celery_app.py`
- Test: `tests/unit/tasks/__init__.py` (empty, package marker)
- Test: `tests/unit/tasks/test_celery_app.py`

**Interfaces:**
- Consumes: `CelerySettings` (Task 1, `src/core/config`).
- Produces: `src/tasks/celery_app.py` — `celery_app: Celery` (module-level instance, fully configured at import time); `run_async(coro: Coroutine[Any, Any, T]) -> T`, which runs `coro` on the current worker child's persistent event loop if one has been initialised (via `worker_process_init`), or via `asyncio.run(coro)` otherwise (so it also works when called directly from a test or from the main process, where no such signal has fired). `QUEUE_NAMES: tuple[str, ...] = ("default", "documents", "ai", "discovery", "integrations")` (the four queues `agent-architecture.md` §5 names, plus `default` for infra-only tasks like Task 3's sample tasks).

- [ ] **Step 1: Write the failing configuration test**

```python
# tests/unit/tasks/test_celery_app.py
import pytest
from src.core.config import get_settings
from src.tasks.celery_app import celery_app

@pytest.fixture(autouse=True)
def _fresh_settings() -> None:
    get_settings.cache_clear()

def test_broker_and_backend_come_from_settings() -> None:
    settings = get_settings().celery
    assert celery_app.conf.broker_url == settings.broker_url
    assert celery_app.conf.result_backend == settings.result_backend_url

def test_reliability_settings_are_applied() -> None:
    settings = get_settings().celery
    assert celery_app.conf.task_acks_late is True
    assert celery_app.conf.worker_prefetch_multiplier == 1
    assert celery_app.conf.broker_transport_options["visibility_timeout"] == (
        settings.broker_visibility_timeout_seconds
    )
    assert celery_app.conf.task_time_limit == settings.task_time_limit_seconds
    assert celery_app.conf.task_soft_time_limit == settings.task_soft_time_limit_seconds
    assert celery_app.conf.worker_max_memory_per_child == settings.worker_max_memory_per_child_kb

def test_default_queue_and_known_queues_are_configured() -> None:
    queue_names = {q.name for q in celery_app.conf.task_queues}
    assert queue_names == {"default", "documents", "ai", "discovery", "integrations"}
    assert celery_app.conf.task_default_queue == "default"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/tasks/test_celery_app.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'src.tasks'`

- [ ] **Step 3: Implement `src/tasks/__init__.py` (empty) and `src/tasks/celery_app.py`'s `celery_app` and `QUEUE_NAMES`**, applying every setting from `CelerySettings` exactly as the test asserts. Build `task_queues` as one `kombu.Queue(name)` per entry in `QUEUE_NAMES`.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/tasks/test_celery_app.py -v`
Expected: PASS

- [ ] **Step 5: Write the failing test for `run_async` outside a worker process**

```python
async def _return_42() -> int:
    return 42

def test_run_async_falls_back_to_asyncio_run_outside_a_worker_process() -> None:
    from src.tasks.celery_app import run_async
    assert run_async(_return_42()) == 42
```

- [ ] **Step 6: Run test to verify it fails**

Run: `uv run pytest tests/unit/tasks/test_celery_app.py::test_run_async_falls_back_to_asyncio_run_outside_a_worker_process -v`
Expected: FAIL — `ImportError: cannot import name 'run_async'`

- [ ] **Step 7: Implement `run_async`** with a module-level `_worker_loop: asyncio.AbstractEventLoop | None = None`, a `@worker_process_init.connect`-decorated handler that sets `_worker_loop = asyncio.new_event_loop()` (per the "initialise in `worker_process_init`, never `worker_init`" constraint), and `run_async` using `_worker_loop.run_until_complete(coro)` when `_worker_loop is not None`, else `asyncio.run(coro)`.

- [ ] **Step 8: Run test to verify it passes**

Run: `uv run pytest tests/unit/tasks/test_celery_app.py -v`
Expected: PASS (all tests in the file)

- [ ] **Step 9: Write the failing test proving the persistent loop survives across two calls (Review Focus — "per-child" initialisation is real, not just present)**

```python
def test_run_async_reuses_the_same_worker_loop_across_calls() -> None:
    from src.tasks import celery_app as celery_app_module
    celery_app_module._worker_loop = asyncio.new_event_loop()
    try:
        first_loop_id = id(celery_app_module._worker_loop)
        celery_app_module.run_async(_return_42())
        second_loop_id = id(celery_app_module._worker_loop)
        assert first_loop_id == second_loop_id  # run_async never replaces it
    finally:
        celery_app_module._worker_loop.close()
        celery_app_module._worker_loop = None
```

- [ ] **Step 10: Run test to verify it passes**

Run: `uv run pytest tests/unit/tasks/test_celery_app.py -v`
Expected: PASS without further implementation change, since Step 7's `run_async` only reads `_worker_loop`, never reassigns it. If this fails, the bug is `run_async` mutating the module-level loop; fix that, not the test.

- [ ] **Step 11: Run the full suite, lint and types**

Run: `uv run pytest tests/ -q && uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy src`
Expected: all green.

- [ ] **Step 12: Commit**

```bash
git add src/tasks/__init__.py src/tasks/celery_app.py tests/unit/tasks/
git commit -m "feat: add the Celery app, reliability settings and the per-child async bridge (F-08)"
```

---

## Task 3: Sample tasks and the real worker/broker round trip

**Files:**
- Create: `src/tasks/sample_tasks.py`
- Test: `tests/integration/test_celery_round_trip.py`
- Modify: `pyproject.toml` — add `celery[redis]>=5.7` to `dependencies`

**Interfaces:**
- Consumes: `celery_app`, `run_async`, `QUEUE_NAMES` (Task 2, `src/tasks/celery_app.py`).
- Produces: `src/tasks/sample_tasks.py` — `ping` (a `@celery_app.task(name="tasks.ping")` function, no arguments, returns `"pong"`); `slow` (a `@celery_app.task(name="tasks.slow", soft_time_limit=1)` function, no arguments, returns `None`, whose async body awaits `asyncio.sleep(5)`); `failing` (a `@celery_app.task(name="tasks.failing")` function, no arguments, whose async body raises `ValueError("boom")`). All three route to the `default` queue (Celery's own default when no `queue=` is given, which Task 2 set to `"default"`).

- [ ] **Step 1: Add the dependency**

Run: `uv add "celery[redis]>=5.7"`
Expected: `pyproject.toml` and `uv.lock` updated; `uv run python3 -c "import celery"` succeeds.

- [ ] **Step 2: Write the failing round-trip test**

```python
# tests/integration/test_celery_round_trip.py
import subprocess
import sys
import time
from pathlib import Path

import pytest
import redis
from celery.exceptions import SoftTimeLimitExceeded

from src.core.config import get_settings
from src.tasks.celery_app import celery_app

REPO_ROOT = Path(__file__).resolve().parents[2]


def _ping_broker_or_skip() -> None:
    settings = get_settings().celery
    try:
        redis.Redis.from_url(settings.broker_url, socket_connect_timeout=1).ping()
    except redis.RedisError as exc:
        pytest.skip(f"Celery broker not reachable at {settings.broker_url}: {exc}")


@pytest.fixture
def worker_process():
    _ping_broker_or_skip()
    proc = subprocess.Popen(  # noqa: S603
        [sys.executable, "-m", "celery", "-A", "src.tasks.celery_app", "worker",
         "--loglevel=info", "--concurrency=1"],
        cwd=REPO_ROOT,
    )
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if celery_app.control.inspect(timeout=1).ping():
                break
            time.sleep(0.5)
        else:
            proc.terminate()
            pytest.fail("Celery worker did not become ready in time")
        yield proc
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def test_ping_task_round_trips_through_a_real_worker(worker_process) -> None:
    from src.tasks.sample_tasks import ping

    result = ping.delay()
    assert result.get(timeout=10) == "pong"


def test_slow_task_is_killed_by_its_soft_time_limit(worker_process) -> None:
    from src.tasks.sample_tasks import slow

    result = slow.delay()
    with pytest.raises(SoftTimeLimitExceeded):
        result.get(timeout=10)


def test_failing_task_surfaces_its_real_exception(worker_process) -> None:
    from src.tasks.sample_tasks import failing

    result = failing.delay()
    with pytest.raises(ValueError, match="boom"):
        result.get(timeout=10)
```

Read `tests/integration/test_mongo_client.py` first and match this repo's existing naming/structure conventions for the parts the sketch above doesn't pin (fixture placement, imports order) — its behaviour (which broker check, which three assertions) is fixed by this step.

- [ ] **Step 3: Run test to verify it fails**

Run: `uv run pytest tests/integration/test_celery_round_trip.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'src.tasks.sample_tasks'` (after the broker-reachability skip passes, assuming Task 1's `valkey` service is running)

- [ ] **Step 4: Implement `src/tasks/sample_tasks.py`** per the Interfaces block above.

- [ ] **Step 5: Run test to verify it passes**

Run: `uv run pytest tests/integration/test_celery_round_trip.py -v`
Expected: PASS (all three tests — the ping round trip, the soft-time-limit kill against a real `asyncio.sleep` rather than a blocking one, and the real exception propagating out of `result.get()` as itself, not swallowed by `run_async`)

- [ ] **Step 6: Run the full suite, lint and types**

Run: `uv run pytest tests/ -q && uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy src`
Expected: all green.

- [ ] **Step 7: Commit**

```bash
git add pyproject.toml uv.lock src/tasks/sample_tasks.py tests/integration/test_celery_round_trip.py
git commit -m "feat: add sample Celery tasks and a real worker/broker round-trip test (F-08)"
```
