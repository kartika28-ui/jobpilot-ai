"""Global rate limiting (security-design.md §10, roadmap F-10).

Reads its limiter and settings from ``request.app.state.container`` at
dispatch time, the same pattern the auth routes use, rather than taking
them as constructor kwargs — the container isn't built until the app's
lifespan starts, which hasn't necessarily happened yet for every caller
(three existing unit test files build the app without running it).

``dispatch`` catches ``RateLimitedError`` and returns the envelope
response itself, rather than raising it. FastAPI's registered exception
handlers only run for exceptions raised from a route/endpoint — an
exception raised from inside another middleware's ``dispatch`` propagates
straight past them to the generic 500 handler instead (confirmed against
a minimal repro; this is a real Starlette/FastAPI limitation, not a
plan or registration-order mistake).
"""

from typing import TYPE_CHECKING, Any

from redis.exceptions import RedisError
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from src.api.exception_handlers import domain_error_response
from src.core.config import AuthSettings
from src.core.exceptions import RateLimitedError
from src.core.logging import get_logger
from src.core.security.tokens import InvalidTokenError, decode_access_token

logger = get_logger(__name__)

if TYPE_CHECKING:
    from src.core.container import AppContainer

_BEARER_PREFIX = "bearer "


def key_for_request(request: Request | Any, auth_settings: AuthSettings) -> str:
    authorization = request.headers.get("authorization", "")
    if authorization.lower().startswith(_BEARER_PREFIX):
        token = authorization[len(_BEARER_PREFIX) :]
        try:
            payload = decode_access_token(token, auth_settings)
        except InvalidTokenError:
            pass
        else:
            return f"principal:{payload.candidate_id}"

    client_host = request.client.host if request.client is not None else "unknown"
    return f"ip:{client_host}"


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        container: AppContainer | None = getattr(request.app.state, "container", None)
        if container is None or not container.settings.rate_limit.enabled:
            return await call_next(request)

        key = key_for_request(request, container.settings.auth)
        try:
            allowed = await container.rate_limiter.allow(key)
        except RedisError as redis_error:
            # Abuse protection must not become a single point of failure:
            # a 2-4 person local tool with Valkey down should still serve
            # /health and everything else, not 500 on every request.
            logger.warning("rate_limiter_unavailable", error=str(redis_error))
            return await call_next(request)

        if not allowed:
            rate_limited = RateLimitedError(
                retry_after_seconds=container.settings.rate_limit.window_seconds
            )
            return domain_error_response(request, rate_limited)

        return await call_next(request)
