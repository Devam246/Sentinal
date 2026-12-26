import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from functools import partial

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from sqlalchemy import URL, Engine
from starlette.exceptions import HTTPException

from sentinel.api.errors import handle_denial, handle_http
from sentinel.api.financial import handle_financial
from sentinel.api.health import health_router
from sentinel.api.identity import identity_router
from sentinel.api.loans import loan_router
from sentinel.api.middleware import InputBounds, correlate
from sentinel.api.transfers import transfer_router
from sentinel.config import load_settings
from sentinel.domain.access import Denial
from sentinel.domain.finance import FinancialError
from sentinel.persistence.database import build_engine, check_database


def create_app(*, probe: Callable[[], bool] | None = None, engine: Engine | None = None) -> FastAPI:
    settings = load_settings()
    logger = logging.getLogger("sentinel")
    logger.setLevel(settings.log_level)
    if not logger.handlers:
        logger.addHandler(logging.StreamHandler())
    logger.propagate = False

    managed = engine is None
    if engine is None:
        url = URL.create(
            "postgresql+psycopg",
            username="sentinel_runtime",
            password=settings.db_password.get_secret_value(),
            host=settings.db_host,
            port=settings.db_port,
            database="sentinel",
        )
        engine = build_engine(url, settings.db_timeout_seconds, settings.pool_size)
    if probe is None:
        probe = partial(check_database, engine)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            if managed and engine is not None:
                engine.dispose()

    app = FastAPI(
        title="Sentinel",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        redirect_slashes=False,
        lifespan=lifespan,
    )
    app.state.engine = engine
    app.add_middleware(InputBounds)
    app.middleware("http")(correlate)
    app.add_exception_handler(Denial, handle_denial)
    app.add_exception_handler(FinancialError, handle_financial)
    app.add_exception_handler(HTTPException, handle_http)
    app.add_exception_handler(RequestValidationError, handle_http)
    app.include_router(health_router(probe))
    signing_key = bytes.fromhex(settings.jwt_key.get_secret_value())
    app.include_router(
        identity_router(
            engine,
            signing_key,
            bytes.fromhex(settings.limiter_key.get_secret_value()),
        )
    )
    app.include_router(transfer_router(engine, signing_key))
    app.include_router(loan_router(engine, signing_key))
    return app
