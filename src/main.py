"""ASGI entry point. Kept thin: all wiring happens in ``create_app``."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from src.api.exception_handlers import register_exception_handlers
from src.api.health import router as health_router
from src.api.middleware.rate_limit import RateLimitMiddleware
from src.api.middleware.request_context import RequestContextMiddleware
from src.api.v1.auth.routes import router as auth_router
from src.core.config import get_settings
from src.core.container import AppContainer
from src.core.logging import configure_logging
from src.database.index_registry import ensure_indexes
from src.repositories.audit_logs import AUDIT_LOG_INDEXES
from src.repositories.candidates import CANDIDATE_INDEXES

_INDEX_REGISTRY = {**CANDIDATE_INDEXES, **AUDIT_LOG_INDEXES}


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    container = AppContainer(get_settings())
    await container.connect()
    await ensure_indexes(container.mongo.database, _INDEX_REGISTRY)
    app.state.container = container
    try:
        yield
    finally:
        await container.disconnect()


def create_app() -> FastAPI:
    configure_logging(get_settings().log)

    app = FastAPI(title="JobPilot AI", version="0.1.0", lifespan=_lifespan)
    # Starlette's last-added middleware is outermost (runs first on the
    # way in) — RequestContextMiddleware is added second so request_id
    # exists before RateLimitMiddleware's own 429 response is built.
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)
    app.include_router(health_router)
    app.include_router(auth_router)
    return app


app = create_app()
