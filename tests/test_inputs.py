import secrets

import pytest
from httpx import ASGITransport, AsyncClient

from sentinel.config import load_settings
from sentinel.main import create_app
from sentinel.security.passwords import hasher, matches


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    for field in ["DB_PASSWORD", "JWT_KEY", "LIMITER_KEY"]:
        monkeypatch.setenv("SENTINEL_" + field, secrets.token_hex(32))


@pytest.mark.parametrize("key", ["JWT_KEY", "LIMITER_KEY"])
def test_mandatory_keys(key, monkeypatch):
    monkeypatch.delenv("SENTINEL_" + key)
    with pytest.raises(RuntimeError):
        load_settings()


def test_independent_keys(monkeypatch):
    monkeypatch.setenv("SENTINEL_JWT_KEY", load_settings().limiter_key.get_secret_value())
    with pytest.raises(RuntimeError):
        load_settings()


def test_argon2():
    value = secrets.token_hex(16)
    first = hasher.hash(value)
    assert first.startswith("$argon2id$") and first != hasher.hash(value)
    assert matches(first, value)
    assert not matches(first, value + " ")
    assert not matches(None, value)
    with pytest.raises(RuntimeError):
        matches("!", value)


@pytest.mark.anyio
async def test_bounds_and_validation():
    app = create_app()
    secret = secrets.token_hex(16)

    async def chunks():
        yield b"a" * 8192
        yield b"b"

    path = "/api/v1/auth/login"
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        assert (
            await client.post(path, content=chunks(), headers={"Content-Type": "application/json"})
        ).status_code == 413
        assert (await client.post(path, content=secret)).status_code == 415
        assert (
            await client.post(path, content="{", headers={"Content-Type": "application/json"})
        ).status_code == 400
        for bad in [
            {"username": "alice", "password": secret, "role": "admin"},
            {"username": "alice", "password": 5},
            {"username": "alice", "password": secret, "owner_user_id": secret},
            {"username": "álîce", "password": secret},
            {"username": "alice", "password": "p" * 129},
        ]:
            result = await client.post(path, json=bad)
            assert result.status_code == 422
            assert secret not in result.text
        assert (
            await client.post("/api/v1/auth/logout", json={"session_id": secret})
        ).status_code == 400


@pytest.mark.anyio
@pytest.mark.parametrize(
    "data",
    [
        b'{"amount":"1","amount":"2","currency":"USD"}',
        b'{"amount":"1","amou\\u006et":"2","currency":"USD"}',
        b'{"amount":NaN,"currency":"USD"}',
        b'{"amount":Infinity,"currency":"USD"}',
    ],
)
async def test_ambiguous_json(data):
    app = create_app()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        response = await client.post(
            "/api/v1/loans", content=data, headers={"Content-Type": "application/json"}
        )
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "MALFORMED_REQUEST"
        assert "amount" not in response.text
