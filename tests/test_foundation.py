import json
import secrets
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from sentinel.config import load_settings
from sentinel.main import create_app
from tests.contract import POLICY


@pytest.fixture
def anyio_backend():
    return "asyncio"


@asynccontextmanager
async def api_client(app):
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        yield client


@pytest.fixture(autouse=True)
def environment(monkeypatch):
    for field in ("DB_HOST", "DB_PORT", "DB_TIMEOUT_SECONDS", "POOL_SIZE", "LOG_LEVEL"):
        monkeypatch.delenv("SENTINEL_" + field, raising=False)
    monkeypatch.setenv("SENTINEL_DB_PASSWORD", secrets.token_hex(32))
    monkeypatch.setenv("SENTINEL_JWT_KEY", secrets.token_hex(32))
    monkeypatch.setenv("SENTINEL_LIMITER_KEY", secrets.token_hex(32))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("DB_PASSWORD", None),
        ("DB_PASSWORD", "short"),
        ("DB_PASSWORD", " " * 40),
        ("DB_HOST", "external.invalid"),
        ("DB_PORT", "65536"),
        ("DB_TIMEOUT_SECONDS", "0"),
        ("POOL_SIZE", "11"),
        ("LOG_LEVEL", "DEBUG"),
    ],
)
def test_invalid_settings_fail_closed(monkeypatch, field, value):
    name = "SENTINEL_" + field
    if value is None:
        monkeypatch.delenv(name)
    else:
        monkeypatch.setenv(name, value)
    with pytest.raises(RuntimeError, match="environment|generated"):
        create_app()


def test_secret_repr():
    config = load_settings()
    assert config.db_password.get_secret_value() not in repr(config)


@pytest.mark.anyio
async def test_inventory_and_headers():
    app = create_app(probe=lambda: True)
    expected = [(path, method) for method, path in POLICY]
    assert len(expected) == 11
    assert [
        (r.path, m)
        for group in app.routes
        for r in group.effective_route_contexts()
        for m in r.methods
    ] == expected
    assert list(app.openapi()["paths"]) == [path for path, _ in expected]
    assert list(app.openapi()["paths"]["/health"]) == ["get"]
    async with api_client(app) as client:
        supplied = str(uuid4())
        response = await client.get("/health", headers={"X-Request-ID": supplied})
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["x-content-type-options"] == "nosniff"
        identifier = response.headers["x-request-id"]
        assert UUID(identifier).version == 4
        assert identifier != supplied
        assert (await client.get("/health")).headers["x-request-id"] != identifier


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/docs",
        "/redoc",
        "/openapi.json",
        "/docs/oauth2-redirect",
        "/health/",
        "/api/v1/loans/123/repay",
        "/graphql",
        "/merchant/login",
        "/api/v1/merchants/list",
        "/api/v1/payments/send",
        "/api/virtual-cards/list",
        "/api/bill-categories",
        "/api/billers/list",
        "/api/bill-payments/send",
        "/dashboard",
        "/update_bio",
        "/upload_profile_picture",
        "/forgot-password",
        "/reset-password",
        "/api/v1/auth/reset-password",
        "/debug",
        "/.env",
        "/metadata",
        "/api/login",
        "/api/check_balance",
        "/api/transfer",
        "/api/ai/chat",
        "/api/v1/auth/register",
    ],
)
@pytest.mark.anyio
async def test_unregistered(path):
    async with api_client(create_app(probe=lambda: True)) as client:
        response = await client.get(path, follow_redirects=False)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "RESOURCE_NOT_FOUND"


@pytest.mark.anyio
async def test_wrong_method():
    async with api_client(create_app(probe=lambda: True)) as client:
        response = await client.post("/health")
        assert response.status_code == 405
        assert response.headers["allow"] == "GET"


@pytest.mark.anyio
async def test_database_failure():
    async with api_client(create_app(probe=lambda: False)) as client:
        response = await client.get("/health")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"


@pytest.mark.anyio
async def test_redacted_exception_and_log(caplog):
    import logging

    marker = secrets.token_hex(32)

    def broken():
        raise RuntimeError(marker)

    app = create_app(probe=broken)
    logger = logging.getLogger("sentinel")
    logger.addHandler(caplog.handler)
    try:
        async with api_client(app) as client:
            response = await client.get(
                "/health", params={"private": marker}, headers={"Authorization": marker}
            )
    finally:
        logger.removeHandler(caplog.handler)
    assert response.status_code == 500
    assert marker not in response.text + caplog.text
    identifier = response.headers["x-request-id"]
    assert response.json()["error"]["request_id"] == identifier
    assert json.loads(caplog.records[-1].message) == {
        "event": "http_response",
        "request_id": identifier,
        "route": "/health",
        "status": 500,
    }


@pytest.mark.anyio
async def test_real_engine_closed_loopback_port(monkeypatch):
    import socket

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        monkeypatch.setenv("SENTINEL_DB_HOST", "127.0.0.1")
        monkeypatch.setenv("SENTINEL_DB_PORT", str(sock.getsockname()[1]))
        async with api_client(create_app()) as client:
            assert (await client.get("/health")).status_code == 503
