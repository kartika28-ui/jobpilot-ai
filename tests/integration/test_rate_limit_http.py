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

TEST_MONGO_URL = os.environ.get("MONGODB_TEST_URL", "mongodb://localhost:27018")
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
    monkeypatch.setenv("MONGODB_URL", TEST_MONGO_URL)
    monkeypatch.setenv("MONGODB_DATABASE", db_name)
    monkeypatch.setenv("RATE_LIMIT_REQUESTS_PER_WINDOW", "2")
    # Deliberately not the default (60): proves Retry-After reflects the
    # real configured window rather than happening to match a hardcoded
    # value that coincides with the default (Review Focus #5).
    monkeypatch.setenv("RATE_LIMIT_WINDOW_SECONDS", "37")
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
        assert third.headers["Retry-After"] == "37"

    asyncio.run(body())


def test_unreachable_redis_fails_open_instead_of_500ing_every_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Abuse protection must not become a single point of failure for a
    # 2-4 person local tool: if Valkey is down, requests (including
    # /health) must still succeed, not 500.
    async def body() -> None:
        db_name = f"ratelimit_http_{uuid.uuid4().hex[:12]}"
        monkeypatch.setenv("RATE_LIMIT_REDIS_URL", "redis://localhost:1/0")
        async with (
            _running_app(db_name, monkeypatch) as app,
            AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http,
        ):
            response = await http.get("/health")

        assert response.status_code == 200

    asyncio.run(body())
