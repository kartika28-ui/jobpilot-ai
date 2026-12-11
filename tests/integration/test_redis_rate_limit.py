import asyncio
import os
import uuid

import pytest
import redis.asyncio as redis
from redis.exceptions import RedisError

from src.core.security.redis_rate_limit import RedisFixedWindowRateLimiter

REDIS_URL = os.environ.get("RATE_LIMIT_REDIS_URL", "redis://localhost:6380/2")


async def _ping_or_skip(client: redis.Redis) -> None:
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
