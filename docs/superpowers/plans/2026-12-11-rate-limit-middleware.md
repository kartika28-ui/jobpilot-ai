# F-10 Rate Limit Middleware Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the API a real rate limiter — keyed by authenticated principal where a valid bearer token is present, by client IP otherwise — backed by the Valkey instance F-08 already stood up, returning `429 RATE_LIMITED` with `Retry-After` when exceeded, registered globally in the app.

**Architecture:** A `RedisFixedWindowRateLimiter` (atomic `INCR`+`EXPIRE` against Valkey) backs a `RateLimitMiddleware` that reads its limiter and settings from `request.app.state.container` — the same pattern F-06's auth routes already use — rather than taking them as constructor kwargs, since the container isn't built until the app's lifespan starts. Middleware order matters: `RequestContextMiddleware` must run *outside* `RateLimitMiddleware` (added to the app *after* it — Starlette's last-added-is-outermost rule, confirmed empirically below) so `request.state.request_id` exists by the time the limiter's own 429 response is built.

**Tech Stack:** `redis.asyncio.Redis` (already a transitive dependency via `celery[redis]` from F-08) against the same Valkey instance, on a separate logical DB (`/2`, since `/0` is the Celery broker and `/1` is its result backend).

**Spec:** `docs/implementation/implementation-roadmap.md` (task F-10), `docs/implementation/technical-decisions.md` (decision D6's "Redis if/when one is already in place for the broker" — F-08 already stood Valkey up, so this is that moment), `docs/architecture/security-design.md` §10 (rate limiting), `CLAUDE.md` §19.5.

## Global Constraints

- The limiter is backed by Valkey, not MongoDB, per D6's own conditional: F-08 already stood up a broker, so this task uses it rather than building a second counter mechanism.
- A limit exceeded returns 429 with `RATE_LIMITED` and `Retry-After` (roadmap F-10 acceptance criteria) — already supported by the existing `RateLimitedError`/`_handle_domain_error` plumbing from F-06; this task reuses it, not reinvents it.
- The limiter is active in the app, provable by a structural test (roadmap F-10 acceptance criteria), not just present in source.
- No `os.getenv` outside `core/config/` (project-wide convention).
- This task does **not** replace F-06's existing per-email login limiter (`src/core/security/rate_limit.py::FixedWindowRateLimiter`) — that one defends one specific axis (credential stuffing against one email from many IPs) that an IP/principal-keyed limiter doesn't cover. Both are kept; `src/services/auth/service.py` is not touched by this plan.
- "Configured per route group" (roadmap F-10) is implemented as one global limit for now, not a per-group config map — there is only one route group with distinct traffic characteristics today (auth, which already has F-06's own limiter); a second one to actually differentiate against doesn't exist yet. Revisit when it does.
- `tests/unit/api/test_health.py`, `test_exception_handlers.py` and `test_request_context.py` build `create_app()` via `tests/conftest.py`'s `app`/`client` fixtures, which never run the app's lifespan — confirmed by inspection, not a maybe. `request.app.state.container` will not exist when their requests reach `RateLimitMiddleware`. The middleware must tolerate this (treat a missing container the same as `enabled=False`, i.e. call `call_next` directly) rather than raising `AttributeError` on every request those three files make.
- Strict TDD: a failing test is written and run before any implementation line (superpowers:test-driven-development).

## Review Focus

- The existing unit tests that call `create_app()` and issue real HTTP requests (`tests/unit/api/test_health.py`, `test_exception_handlers.py`, `test_request_context.py`) must keep passing without needing to know this middleware exists — a default limit tight enough to make the *existing* suite flaky would be a regression nobody asked for, and the real Valkey instance is shared and persists state across repeated local test runs within the same window, not just within one run.
- A 429 response's envelope must still carry a real `request_id`, not `null` — this is the concrete, checkable symptom of getting the `RequestContextMiddleware`/`RateLimitMiddleware` registration order backwards.
- An unauthenticated request (no bearer token, or a garbage one) must be keyed by IP, not crash the middleware or silently exempt the request from limiting.
- Two different principals sharing the same client IP must not share one limiting bucket — the whole point of preferring the principal key when one is available.
- `Retry-After` must reflect the real configured window, not a hardcoded number that drifts from `RATE_LIMIT_WINDOW_SECONDS` if it's ever changed.

---

## Task 1: `RateLimitSettings` and the Valkey-backed counter

**Files:**
- Modify: `src/core/config/settings.py` — add `RateLimitSettings`; add `rate_limit` field to `Settings`/`get_settings()`.
- Modify: `src/core/config/__init__.py` — export `RateLimitSettings`.
- Modify: `.env.example` and `.env` — document/set the new settings.
- Create: `src/core/security/redis_rate_limit.py`
- Test: `tests/unit/core/test_rate_limit_settings.py`
- Test: `tests/integration/test_redis_rate_limit.py`

**Interfaces:**
- Produces: `RateLimitSettings` (`_Section`, env prefix `RATE_LIMIT_`) with `redis_url: str = "redis://localhost:6380/2"`, `requests_per_window: PositiveInt = 300`, `window_seconds: PositiveInt = 60`, `enabled: bool = True`. `Settings.rate_limit: RateLimitSettings`.
- Produces: `src/core/security/redis_rate_limit.py` — `RedisFixedWindowRateLimiter`, `__init__(self, redis_client: "redis.asyncio.Redis", *, limit: int, window_seconds: int) -> None`, `async def allow(self, key: str) -> bool`.

- [ ] **Step 1: Write the failing settings test**

```python
# tests/unit/core/test_rate_limit_settings.py
import pytest
from src.core.config import RateLimitSettings, get_settings

@pytest.fixture(autouse=True)
def _fresh_settings() -> None:
    get_settings.cache_clear()

def test_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("RATE_LIMIT_REDIS_URL", "RATE_LIMIT_REQUESTS_PER_WINDOW"):
        monkeypatch.delenv(key, raising=False)
    settings = RateLimitSettings(_env_file=None)  # type: ignore[call-arg]
    assert settings.redis_url == "redis://localhost:6380/2"
    assert settings.requests_per_window == 300
    assert settings.window_seconds == 60
    assert settings.enabled is True

def test_get_settings_exposes_rate_limit_section() -> None:
    assert isinstance(get_settings().rate_limit, RateLimitSettings)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/core/test_rate_limit_settings.py -v`
Expected: FAIL — `ImportError: cannot import name 'RateLimitSettings' from 'src.core.config'`

- [ ] **Step 3: Implement `RateLimitSettings` in `src/core/config/settings.py`, following the existing `_Section` pattern; wire into `Settings`/`get_settings()`; export from `src/core/config/__init__.py`**

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/core/test_rate_limit_settings.py -v`
Expected: PASS

- [ ] **Step 5: Document the new settings**

Add to `.env.example`:
```text
# Rate limiting (F-10). Same Valkey instance as Celery, a different
# logical DB (0=broker, 1=result backend, 2=rate limiting).
RATE_LIMIT_REDIS_URL=redis://localhost:6380/2
RATE_LIMIT_REQUESTS_PER_WINDOW=300
RATE_LIMIT_WINDOW_SECONDS=60
RATE_LIMIT_ENABLED=true
```
Add the same four lines to the project's own `.env`.

- [ ] **Step 6: Write the failing counter test**

```python
# tests/integration/test_redis_rate_limit.py
import asyncio
import os
import uuid

import pytest
import redis.asyncio as redis
from redis.exceptions import RedisError

from src.core.security.redis_rate_limit import RedisFixedWindowRateLimiter

REDIS_URL = os.environ.get("RATE_LIMIT_REDIS_URL", "redis://localhost:6380/2")


async def _ping_or_skip(client: "redis.Redis") -> None:
    try:
        await client.ping()
    except RedisError as exc:
        pytest.skip(f"Valkey/Redis not reachable at {REDIS_URL}: {exc}")


def test_allows_up_to_the_limit_then_blocks() -> None:
    async def body() -> None:
        client = redis.Redis.from_url(REDIS_URL)
        await _ping_or_skip(client)
        key = f"test-{uuid.uuid4().hex[:8]}"
        try:
            limiter = RedisFixedWindowRateLimiter(client, limit=3, window_seconds=60)
            results = [await limiter.allow(key) for _ in range(4)]
            assert results == [True, True, True, False]
        finally:
            await client.delete(f"ratelimit:{key}")
            await client.aclose()

    asyncio.run(body())


def test_different_keys_have_independent_budgets() -> None:
    async def body() -> None:
        client = redis.Redis.from_url(REDIS_URL)
        await _ping_or_skip(client)
        key_a, key_b = f"test-a-{uuid.uuid4().hex[:8]}", f"test-b-{uuid.uuid4().hex[:8]}"
        try:
            limiter = RedisFixedWindowRateLimiter(client, limit=1, window_seconds=60)
            assert await limiter.allow(key_a) is True
            assert await limiter.allow(key_b) is True  # independent budget, not shared with key_a
            assert await limiter.allow(key_a) is False
        finally:
            await client.delete(f"ratelimit:{key_a}", f"ratelimit:{key_b}")
            await client.aclose()

    asyncio.run(body())
```

- [ ] **Step 7: Run test to verify it fails**

Run: `uv run pytest tests/integration/test_redis_rate_limit.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'src.core.security.redis_rate_limit'` (or a skip if Valkey isn't running — start it: `docker compose -f docker-compose.infra.yml up -d valkey`)

- [ ] **Step 8: Implement `RedisFixedWindowRateLimiter`** — `allow(key)` increments `f"ratelimit:{key}"` via `INCR`, sets `EXPIRE` to `window_seconds` only when the incremented count is `1` (i.e. this call created the key), and returns `count <= limit`. Note in a comment that this is the simple (not Lua-atomic) fixed-window pattern — the tiny race between `INCR` and `EXPIRE` on key creation is an accepted, documented trade-off for a 2-4 person tool, not an oversight.

- [ ] **Step 9: Run test to verify it passes**

Run: `uv run pytest tests/integration/test_redis_rate_limit.py -v`
Expected: PASS

- [ ] **Step 10: Run the full suite, lint and types**

Run: `uv run pytest tests/ -q && uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy src`
Expected: all green.

- [ ] **Step 11: Commit**

```bash
git add src/core/config/settings.py src/core/config/__init__.py src/core/security/redis_rate_limit.py .env.example tests/unit/core/test_rate_limit_settings.py tests/integration/test_redis_rate_limit.py
git commit -m "feat: add rate-limit settings and the Valkey-backed fixed-window counter (F-10)"
```

---

## Task 2: `RateLimitMiddleware` and container wiring

**Files:**
- Modify: `src/core/container.py` — add `rate_limiter: RedisFixedWindowRateLimiter` built from `RateLimitSettings`; close its Redis client in `disconnect()`.
- Create: `src/api/middleware/rate_limit.py`
- Modify: `src/main.py` — register the middleware in the correct order.
- Test: `tests/unit/api/test_rate_limit_middleware.py`

**Interfaces:**
- Consumes: `RedisFixedWindowRateLimiter` (Task 1); `RateLimitSettings`, `AuthSettings` (`src/core/config`); `RateLimitedError` (`src/core/exceptions`); `decode_access_token`, `InvalidTokenError` (`src/core/security/tokens`).
- Produces: `src/core/container.py` — `AppContainer.rate_limiter: RedisFixedWindowRateLimiter`; `AppContainer.disconnect()` also closes the rate-limiter's Redis client.
- Produces: `src/api/middleware/rate_limit.py` — `RateLimitMiddleware(BaseHTTPMiddleware)` with no custom `__init__` (reads everything from `request.app.state.container` inside `dispatch`); a module-level `key_for_request(request: Request, auth_settings: AuthSettings) -> str` (`"principal:{candidate_id}"` if the `Authorization` header holds a bearer token that decodes successfully, else `"ip:{request.client.host}"`, or `"ip:unknown"` if `request.client` is `None`), exported so it can be unit-tested without a running limiter.

- [ ] **Step 1: Write the failing key-derivation test (unit, no infra)**

```python
# tests/unit/api/test_rate_limit_middleware.py
from types import SimpleNamespace

from src.api.middleware.rate_limit import key_for_request
from src.core.config import AuthSettings
from src.core.security.tokens import Role, TokenPayload, create_access_token


def _settings() -> AuthSettings:
    return AuthSettings(_env_file=None, jwt_secret="a-sufficiently-long-test-secret-value")  # type: ignore[call-arg]


def _request(headers: dict[str, str], client_host: str | None = "198.51.100.7") -> SimpleNamespace:
    client = SimpleNamespace(host=client_host) if client_host is not None else None
    return SimpleNamespace(headers=headers, client=client)


def test_keys_by_principal_when_a_valid_bearer_token_is_present() -> None:
    settings = _settings()
    token = create_access_token(
        TokenPayload(candidate_id="c1", email="a@example.com", role=Role.CANDIDATE), settings
    )

    key = key_for_request(_request({"authorization": f"Bearer {token}"}), settings)

    assert key == "principal:c1"


def test_keys_by_ip_when_there_is_no_authorization_header() -> None:
    key = key_for_request(_request({}), _settings())

    assert key == "ip:198.51.100.7"


def test_keys_by_ip_when_the_bearer_token_is_garbage() -> None:
    key = key_for_request(_request({"authorization": "Bearer not-a-real-token"}), _settings())

    assert key == "ip:198.51.100.7"


def test_keys_by_unknown_ip_when_request_client_is_none() -> None:
    key = key_for_request(_request({}, client_host=None), _settings())

    assert key == "ip:unknown"


def test_two_principals_sharing_an_ip_get_different_keys() -> None:
    settings = _settings()
    token_a = create_access_token(
        TokenPayload(candidate_id="a", email="a@example.com", role=Role.CANDIDATE), settings
    )
    token_b = create_access_token(
        TokenPayload(candidate_id="b", email="b@example.com", role=Role.CANDIDATE), settings
    )

    key_a = key_for_request(_request({"authorization": f"Bearer {token_a}"}), settings)
    key_b = key_for_request(_request({"authorization": f"Bearer {token_b}"}), settings)

    assert key_a != key_b
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/api/test_rate_limit_middleware.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'src.api.middleware.rate_limit'`

- [ ] **Step 3: Implement `key_for_request` and `RateLimitMiddleware.dispatch`** in `src/api/middleware/rate_limit.py`. `dispatch` reads `container = getattr(request.app.state, "container", None)`; if `container is None` or `not container.settings.rate_limit.enabled`, calls `call_next` directly (per the Global Constraints note — the lifespan hasn't necessarily run, as it genuinely hasn't for three existing unit test files); otherwise computes the key, calls `await container.rate_limiter.allow(key)`, and on `False` raises `RateLimitedError(retry_after_seconds=container.settings.rate_limit.window_seconds)` instead of calling `call_next`.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/api/test_rate_limit_middleware.py -v`
Expected: PASS

- [ ] **Step 5: Wire `rate_limiter` into `AppContainer`**

In `src/core/container.py`, add a `redis.asyncio.Redis.from_url(settings.rate_limit.redis_url)` client and a `RedisFixedWindowRateLimiter` built from it plus `settings.rate_limit`, stored as `self.rate_limiter`. In `disconnect()`, also `await` closing that Redis client.

- [ ] **Step 6: Register the middleware in `src/main.py`, in the order that keeps `request_id` available (Review Focus #2)**

```python
app.add_middleware(RateLimitMiddleware)
app.add_middleware(RequestContextMiddleware)
```

This order is deliberate, not incidental — Starlette's last-`add_middleware`-call is outermost (runs first on the way in), confirmed empirically during planning: adding `RequestContextMiddleware` second makes it run before `RateLimitMiddleware`, so `request.state.request_id` is already set by the time the limiter's own 429 gets built.

- [ ] **Step 7: Run the full suite, lint and types**

Run: `uv run pytest tests/ -q && uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy src`
Expected: all green, including `tests/unit/api/test_health.py`, `test_exception_handlers.py` and `test_request_context.py` passing unmodified — Step 3's `getattr(..., None)` guard is what keeps them passing without needing to know this middleware exists.

- [ ] **Step 8: Commit**

```bash
git add src/core/container.py src/api/middleware/rate_limit.py src/main.py tests/unit/api/test_rate_limit_middleware.py
git commit -m "feat: add RateLimitMiddleware, keyed by principal or IP (F-10)"
```

---

## Task 3: Real end-to-end proof — 429, `Retry-After`, registration, and the existing suite's safety

**Files:**
- Test: `tests/integration/test_rate_limit_http.py`
- Test: `tests/unit/api/test_rate_limit_registration.py`

**Interfaces:**
- Consumes: `RateLimitMiddleware` (Task 2); the existing `_running_app` pattern from `tests/integration/test_auth_http_flow.py` (read that file first and match its exact shape — env vars via `monkeypatch`, `get_settings.cache_clear()`, `app.router.lifespan_context(app)`).

- [ ] **Step 1: Write the failing structural registration test (Review Focus — "active in the app", provable without hitting real Valkey)**

```python
# tests/unit/api/test_rate_limit_registration.py
from src.api.middleware.rate_limit import RateLimitMiddleware
from src.api.middleware.request_context import RequestContextMiddleware
from src.main import create_app


def test_rate_limit_middleware_is_registered() -> None:
    app = create_app()
    classes = [m.cls for m in app.user_middleware]
    assert RateLimitMiddleware in classes


def test_request_context_runs_outside_rate_limiting() -> None:
    # Starlette's user_middleware list is already outermost-first, so index
    # 0 must be RequestContextMiddleware for request_id to exist before
    # RateLimitMiddleware's dispatch runs (Review Focus #2).
    app = create_app()
    classes = [m.cls for m in app.user_middleware]
    assert classes.index(RequestContextMiddleware) < classes.index(RateLimitMiddleware)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/api/test_rate_limit_registration.py -v`
Expected: FAIL — `RateLimitMiddleware` not in `classes` (not registered yet, if Task 2 isn't done) or, if Task 2 is already done, this may already pass; if so, treat it as a passing regression test and move to Step 3 rather than forcing an artificial red.

- [ ] **Step 3: If Step 2 failed for a real reason, fix `src/main.py`'s registration order; otherwise skip to Step 4.**

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/api/test_rate_limit_registration.py -v`
Expected: PASS

- [ ] **Step 5: Write the failing real end-to-end test**

```python
# tests/integration/test_rate_limit_http.py
import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
import redis.asyncio as redis
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from redis.exceptions import RedisError

from src.core.config import get_settings
from src.main import create_app

RATE_LIMIT_REDIS_URL = os.environ.get("RATE_LIMIT_REDIS_URL", "redis://localhost:6380/2")


async def _ping_redis_or_skip() -> None:
    client = redis.Redis.from_url(RATE_LIMIT_REDIS_URL)
    try:
        await client.ping()
    except RedisError as exc:
        pytest.skip(f"Valkey/Redis not reachable at {RATE_LIMIT_REDIS_URL}: {exc}")
    finally:
        await client.aclose()


@asynccontextmanager
async def _running_app(db_name: str, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[FastAPI]:
    # A tiny, test-local limit — this test proves the *behaviour*, not the
    # app's real default, and must not share the default's budget with
    # every other HTTP-issuing test in the suite (Review Focus #1).
    monkeypatch.setenv("MONGODB_DATABASE", db_name)
    monkeypatch.setenv("RATE_LIMIT_REQUESTS_PER_WINDOW", "2")
    monkeypatch.setenv("RATE_LIMIT_WINDOW_SECONDS", "60")
    get_settings.cache_clear()
    try:
        app = create_app()
        async with app.router.lifespan_context(app):
            yield app
    finally:
        get_settings.cache_clear()


def test_exceeding_the_limit_returns_429_with_retry_after_and_a_request_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def body() -> None:
        await _ping_redis_or_skip()
        db_name = f"ratelimit_http_{uuid.uuid4().hex[:12]}"
        async with _running_app(db_name, monkeypatch) as app:
            # The limiter keys unauthenticated requests by request.client.host,
            # which ASGITransport otherwise reports as the fixed "127.0.0.1"
            # for every test in the suite — a real test-auth_http_flow.py-style
            # integration test that also calls this app unauthenticated would
            # share that exact Redis key, making this test's pass/fail depend
            # on what else ran first. A unique fake client host per run is
            # what actually isolates it, not just using a fresh app/container.
            fake_client = (f"test-{uuid.uuid4().hex[:12]}", 123)
            transport = ASGITransport(app=app, client=fake_client)
            async with AsyncClient(transport=transport, base_url="http://test") as http:
                first = await http.get("/health")
                second = await http.get("/health")
                third = await http.get("/health")

        assert first.status_code == 200
        assert second.status_code == 200
        assert third.status_code == 429
        body_json = third.json()
        assert body_json["error"]["code"] == "RATE_LIMITED"
        assert body_json["request_id"] is not None
        assert "Retry-After" in third.headers
        assert third.headers["Retry-After"] == "60"

    asyncio.run(body())
```

Read `tests/integration/test_auth_http_flow.py` first and match its exact conventions for anything this sketch leaves implicit (import order, fixture style) — its behaviour (three requests, the three assertions, the fresh low limit) is fixed by this step.

- [ ] **Step 6: Run test to verify it fails**

Run: `uv run pytest tests/integration/test_rate_limit_http.py -v`
Expected: FAIL if Task 2 isn't done yet (no 429 ever returned), or PASS if Task 2 is already complete and correct — in which case, per TDD, you still needed to see this fail at some point during Task 2's own development; if Tasks are being executed strictly in order, this will be your first real chance to see it fail, so expect FAIL here.

- [ ] **Step 7: If it failed, make whatever fix is needed and re-run until it passes. If Task 2 already made it pass, confirm the three assertions genuinely exercise real behaviour by temporarily setting `RATE_LIMIT_REQUESTS_PER_WINDOW=100` in this test and confirming the third request now returns 200 — then revert. Do not leave the test weakened.**

- [ ] **Step 8: Run the full suite, lint and types — including confirming the pre-existing `tests/unit/api/test_health.py`, `test_exception_handlers.py` and `test_request_context.py` still pass (Review Focus #1)**

Run: `uv run pytest tests/ -q && uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy src`
Expected: all green, including every test that existed before this plan started.

- [ ] **Step 9: Commit**

```bash
git add tests/integration/test_rate_limit_http.py tests/unit/api/test_rate_limit_registration.py
git commit -m "test: prove the rate limiter end-to-end over real HTTP and Valkey (F-10)"
```
