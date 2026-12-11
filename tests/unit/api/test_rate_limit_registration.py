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
