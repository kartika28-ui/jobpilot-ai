"""A Valkey-backed fixed-window rate limiter (CLAUDE.md §19.5, decision D6).

Unlike `rate_limit.py::FixedWindowRateLimiter` (in-memory, per-process,
built for the login endpoint before this existed), this one is shared
across every API process, since the counter lives in Valkey.
"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import redis.asyncio as redis


class RedisFixedWindowRateLimiter:
    def __init__(self, redis_client: "redis.Redis", *, limit: int, window_seconds: int) -> None:
        self._redis = redis_client
        self._limit = limit
        self._window_seconds = window_seconds

    async def allow(self, key: str) -> bool:
        full_key = f"ratelimit:{key}"
        # Simple (not Lua-atomic) fixed window: there's a tiny race between
        # INCR and EXPIRE on key creation where a crash could leave the key
        # without a TTL. Accepted trade-off for a 2-4 person tool — a Lua
        # script would close it, but isn't needed to be correct for actual
        # rate-limiting purposes.
        count = await self._redis.incr(full_key)
        if count == 1:
            await self._redis.expire(full_key, self._window_seconds)
        return count <= self._limit
