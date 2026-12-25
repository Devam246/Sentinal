import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from functools import partial

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from sqlalchemy import URL, Engine
from starlette.exceptions import HTTPException

from sentinel.api.errors import handle_http
from sentinel.api.health import health_router
from sentinel.api.middleware import correlate
from sentinel.config import load_settings
from sentinel.persistence.database import build_engine, check_database


def create_app(*, probe: Callable[[], bool] | None = None) -> FastAPI:
    settings = load_settings()
    logger = logging.getLogger("sentinel")
    logger.setLevel(settings.log_level)
    if not logger.handlers:
        logger.addHandler(logging.StreamHandler())
    logger.propagate = False

    engine: Engine | None = None
    if probe is None:
        url = URL.create(
            "postgresql+psycopg",
            username="sentinel_runtime",
            password=settings.db_password.get_secret_value(),
            host=settings.db_host,
            port=settings.db_port,
            database="sentinel",
        )
        engine = build_engine(url, settings.db_timeout_seconds, settings.pool_size)
        probe = partial(check_database, engine)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            if engine is not None:
                engine.dispose()

    app = FastAPI(
        title="Sentinel",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        redirect_slashes=False,
        lifespan=lifespan,
    )
    app.middleware("http")(correlate)
    app.add_exception_handler(HTTPException, handle_http)
    app.add_exception_handler(RequestValidationError, handle_http)
    app.include_router(health_router(probe))
    return app
