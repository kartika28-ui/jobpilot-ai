"""A minimal per-process limiter for the login endpoint.

This is deliberately not the general-purpose, per-route rate limiter from
roadmap task F-10 (which will be backed by a MongoDB counter, or the Celery
broker if one exists by then — decision D6). Login is the one endpoint that
needs protection before F-10 exists, because it is reachable without a
token, so it gets a small fixed-window counter of its own. For a single
local process serving 2-4 people, per-process state is enough; this is not
meant to survive a multi-process deployment.
"""

import time
from collections import defaultdict


class FixedWindowRateLimiter:
    def __init__(self, *, limit: int, window_seconds: float = 60.0) -> None:
        self._limit = limit
        self._window_seconds = window_seconds
        self._hits: dict[str, list[float]] = defaultdict(list)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        window_start = now - self._window_seconds
        hits = [hit for hit in self._hits[key] if hit > window_start]
        if len(hits) >= self._limit:
            self._hits[key] = hits
            return False
        hits.append(now)
        self._hits[key] = hits
        return True
