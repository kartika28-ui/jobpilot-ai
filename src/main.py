"""ASGI entry point. Kept thin: all wiring happens in ``create_app``."""

from fastapi import FastAPI

from src.api.exception_handlers import register_exception_handlers
from src.api.health import router as health_router
from src.api.middleware.request_context import RequestContextMiddleware
from src.core.config import get_settings
from src.core.logging import configure_logging


def create_app() -> FastAPI:
    configure_logging(get_settings().log)

    app = FastAPI(title="JobPilot AI", version="0.1.0")
    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)
    app.include_router(health_router)
    return app


app = create_app()
