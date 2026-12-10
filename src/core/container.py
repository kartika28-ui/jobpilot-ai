"""The process-wide object graph.

One instance per process (API or a worker, once workers exist), built once
in ``lifespan`` and held on ``app.state``. Added now because F-06 is the
first feature that needs a live MongoDB connection from a request; it
builds only what F-06 needs — a Mongo client and a login rate limiter —
not a speculative graph for modules that don't exist yet.
"""

from src.core.config import Settings
from src.core.security.rate_limit import FixedWindowRateLimiter
from src.database.mongo import MongoClient


class AppContainer:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.mongo = MongoClient(settings.mongo)
        self.login_rate_limiter = FixedWindowRateLimiter(
            limit=settings.auth.login_rate_limit_per_minute
        )

    async def connect(self) -> None:
        await self.mongo.connect()

    async def disconnect(self) -> None:
        await self.mongo.disconnect()
