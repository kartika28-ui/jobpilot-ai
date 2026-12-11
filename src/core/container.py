"""The process-wide object graph.

One instance per process (API or a worker, once workers exist), built once
in ``lifespan`` and held on ``app.state``. Added in F-06, the first
feature needing a live MongoDB connection from a request; F-10 adds the
Valkey-backed general rate limiter alongside F-06's in-memory, login-only
one.
"""

import redis.asyncio as redis

from src.core.config import Settings
from src.core.security.rate_limit import FixedWindowRateLimiter
from src.core.security.redis_rate_limit import RedisFixedWindowRateLimiter
from src.database.mongo import MongoClient


class AppContainer:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.mongo = MongoClient(settings.mongo)
        self.login_rate_limiter = FixedWindowRateLimiter(
            limit=settings.auth.login_rate_limit_per_minute
        )
        self._rate_limit_redis: redis.Redis = redis.Redis.from_url(
            settings.rate_limit.redis_url, socket_connect_timeout=1, socket_timeout=1
        )
        self.rate_limiter = RedisFixedWindowRateLimiter(
            self._rate_limit_redis,
            limit=settings.rate_limit.requests_per_window,
            window_seconds=settings.rate_limit.window_seconds,
        )

    async def connect(self) -> None:
        await self.mongo.connect()

    async def disconnect(self) -> None:
        await self.mongo.disconnect()
        await self._rate_limit_redis.aclose()
