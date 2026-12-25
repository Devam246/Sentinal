from secrets import token_hex
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from sentinel.main import create_app
from sentinel.security.passwords import provision_passwords

LOGIN = "/api/v1/auth/login"
LOGOUT = "/api/v1/auth/logout"
ACCOUNT = f"/api/v1/accounts/{UUID(int=11)}"
HISTORY = ACCOUNT + "/transactions"


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(scope="module")
def credentials(engines):
    passwords = {name: token_hex(24) for name in ("alice", "bob", "admin")}
    with engines[0].begin() as conn:
        provision_passwords(conn, passwords)
    return passwords


@pytest.fixture
async def api(engines, credentials, monkeypatch):
    monkeypatch.setenv("SENTINEL_JWT_KEY", token_hex(32))
    monkeypatch.setenv("SENTINEL_LIMITER_KEY", token_hex(32))
    with engines[0].begin() as conn:
        conn.execute(text("delete from login_windows"))
    app = create_app(engine=engines[1])
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        yield client


async def login(api, credentials, name):
    response = await api.post(LOGIN, json={"username": name, "password": credentials[name]})
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def denied(response, status):
    assert response.status_code == status
    code, message = {
        401: ("INVALID_AUTHENTICATION", "Invalid authentication."),
        403: ("FORBIDDEN", "Forbidden."),
        404: ("RESOURCE_NOT_FOUND", "Resource not found."),
    }[status]
    assert response.json() == {
        "error": {"code": code, "message": message, "request_id": response.headers["x-request-id"]}
    }


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("actor", "expected"), [(None, 401), ("alice", 200), ("bob", 404), ("admin", 403)]
)
async def test_matrix(api, credentials, actor, expected):
    headers = await login(api, credentials, actor) if actor else {}
    assert (await api.get("/health", headers=headers)).status_code == 200
    assert (
        await api.post(
            LOGIN, json={"username": "alice", "password": credentials["alice"]}, headers=headers
        )
    ).status_code == 200
    for path in (ACCOUNT, HISTORY):
        response = await api.get(path, headers=headers)
        if expected != 200:
            denied(response, expected)
        elif path == ACCOUNT:
            assert response.json() == {
                "account_id": str(UUID(int=11)),
                "balance_cents": 10000,
                "currency": "USD",
                "status": "active",
            }
        else:
            assert response.json() == {"items": [], "next_before_id": None}
    logout = await api.post(LOGOUT, headers=headers)
    if actor:
        assert logout.status_code == 204 and not logout.content
        denied(await api.get(ACCOUNT, headers=headers), 401)
        denied(await api.post(LOGOUT, headers=headers), 401)
    else:
        denied(logout, 401)


@pytest.mark.anyio
async def test_session_isolation_and_binding(api, credentials, engines):
    import os
    from time import time

    import jwt

    from sentinel.security.tokens import issue

    headers = await login(api, credentials, "alice")
    second = await login(api, credentials, "alice")
    key = bytes.fromhex(os.environ["SENTINEL_JWT_KEY"])
    raw = headers["Authorization"].split()[1]
    claims = jwt.decode(raw, key, algorithms=["HS256"], audience="sentinel-api")
    sid = UUID(claims["jti"])
    now = int(time())
    for invalid in (
        "bad",
        issue(key, UUID(int=2), sid, now),
        issue(key, UUID(int=1), sid, now - 999),
        issue(key, UUID(int=1), UUID(int=555), now),
    ):
        denied(await api.get(ACCOUNT, headers={"Authorization": "Bearer " + invalid}), 401)
    denied(await api.get(ACCOUNT, headers=list(headers.items()) * 2), 401)
    assert (await api.post(LOGOUT, headers=headers)).status_code == 204
    assert (await api.get(ACCOUNT, headers=second)).status_code == 200
    with engines[2].connect() as conn:
        assert conn.scalar(
            text("select revoked_at is not null from sessions where id=:id"), {"id": sid}
        )
    with engines[0].begin() as conn:
        conn.execute(
            text(
                "update sessions set issued_at=now()-interval '10 minutes',expires_at=now()-interval '1 second' where user_id=:id and revoked_at is null"
            ),
            {"id": UUID(int=1)},
        )
    denied(await api.get(ACCOUNT, headers=second), 401)


@pytest.mark.anyio
async def test_identity_changes(api, credentials, engines):
    headers = await login(api, credentials, "alice")

    def change(sql):
        with engines[0].begin() as conn:
            conn.execute(text(sql))

    try:
        change("update users set active=false where username_normalized='alice'")
        denied(await api.get(ACCOUNT, headers=headers), 401)
        denied(
            await api.post(LOGIN, json={"username": "alice", "password": credentials["alice"]}), 401
        )
        change("update users set role='admin',active=true where username_normalized='alice'")
        denied(await api.get(HISTORY, headers=headers), 403)
        change("update users set role='customer' where username_normalized='alice'")
        change("update accounts set status='frozen' where opening_cents=10000")
        assert (await api.get(ACCOUNT, headers=headers)).json()["status"] == "frozen"
        assert (await api.get(HISTORY, headers=headers)).status_code == 200
    finally:
        change("update users set active=true,role='customer' where username_normalized='alice'")
        change("update accounts set status='active' where opening_cents=10000")


@pytest.mark.anyio
async def test_audit_and_enumeration(api, credentials, engines, caplog):
    import logging
    import os

    logger = logging.getLogger("sentinel")
    logger.addHandler(caplog.handler)
    try:
        responses = [
            await api.post(LOGIN, json={"username": name, "password": credentials["bob"]})
            for name in ("alice", "missing")
        ]
        for r in responses:
            denied(r, 401)
        good = await api.post(LOGIN, json={"username": "ALICE", "password": credentials["alice"]})
        token = good.json()["access_token"]
        assert good.json()["expires_in"] == 900
        headers = {"Authorization": "Bearer " + token}
        missing = await api.get(f"/api/v1/accounts/{UUID(int=999)}", headers=headers)
        denied(missing, 404)
        closed = await api.post(LOGOUT, headers=headers)
    finally:
        logger.removeHandler(caplog.handler)
    with engines[2].connect() as conn:
        for r, expected in zip(
            [*responses, good, missing, closed],
            [
                ("login", "denied"),
                ("login", "denied"),
                ("login", "success"),
                ("authorization", "denied"),
                ("logout", "success"),
            ],
            strict=True,
        ):
            row = conn.execute(
                text("select action,outcome from audit_events where request_id=:rid"),
                {"rid": UUID(r.headers["x-request-id"])},
            ).one()
            assert row == expected
        outputs = str(conn.execute(text("select * from audit_events")).all()) + caplog.text
        assert all(
            v not in outputs
            for v in [
                token,
                *credentials.values(),
                os.environ["SENTINEL_JWT_KEY"],
                "missing",
                "$argon2id$",
            ]
        )
        assert "http_response" in caplog.text


@pytest.mark.anyio
async def test_internal_errors(api, credentials, engines, monkeypatch):
    from sqlalchemy.exc import OperationalError

    from sentinel.application import access

    headers = await login(api, credentials, "alice")

    def broken(*args, **kwargs):
        raise RuntimeError(credentials["alice"])

    def unavailable(*args, **kwargs):
        raise OperationalError(None, None, RuntimeError())

    with engines[2].connect() as conn:
        count = conn.scalar(text("select count(*) from sessions"))
    monkeypatch.setattr(access, "audit", broken)
    response = await api.post(LOGIN, json={"username": "alice", "password": credentials["alice"]})
    assert response.status_code == 500 and credentials["alice"] not in response.text
    with engines[2].connect() as conn:
        assert conn.scalar(text("select count(*) from sessions")) == count
    assert (await api.post(LOGOUT, headers=headers)).status_code == 500
    assert (await api.get(ACCOUNT, headers=headers)).status_code == 200
    monkeypatch.setattr(access.tokens, "verify", broken)
    assert (await api.get(ACCOUNT, headers=headers)).status_code == 500
    monkeypatch.setattr(access.tokens, "verify", unavailable)
    assert (await api.get(ACCOUNT, headers=headers)).status_code == 503


@pytest.fixture
def fixed_window(monkeypatch):
    from datetime import UTC, datetime

    from sentinel.security import quota

    now = datetime.now(UTC)
    monkeypatch.setattr(quota, "window_time", lambda _: now)


@pytest.mark.anyio
async def test_failed_attempts_commit(api, credentials, engines, monkeypatch, fixed_window):
    from sentinel.security import passwords

    calls = []

    def failed(*args):
        calls.append(True)
        return False

    monkeypatch.setattr(passwords, "matches", failed)
    for i in range(6):
        r = await api.post(
            LOGIN,
            json={"username": "unknown" if i % 2 else "UNKNOWN", "password": credentials["bob"]},
            headers={"x-forwarded-for": str(i)},
        )
        if i < 5:
            denied(r, 401)
    assert r.status_code == 429 and 1 <= int(r.headers["Retry-After"]) <= 60
    assert len(calls) == 5
    with engines[2].connect() as conn:
        assert dict(conn.execute(text("select scope,count from login_windows")).all()) == {
            "identity": 5,
            "global": 6,
            "client": 6,
        }


@pytest.mark.anyio
async def test_populated_history(api, credentials, engines):
    # Isolated PostgreSQL read fixture only. No money-moving application code.
    alice = await login(api, credentials, "alice")
    bob = await login(api, credentials, "bob")
    with engines[0].begin() as conn:
        assert conn.scalar(text("select current_database()")) == "sentinel_test"
        assert conn.scalar(text("select count(*) from movements")) == 0
        for value in (11, 12):
            mid = conn.scalar(
                text("""insert into movements(kind,source_account_id,destination_account_id,amount_cents,created_by)
                values('transfer',:a,:b,:amount,:user_id) returning id"""),
                {"a": UUID(int=11), "b": UUID(int=12), "amount": value, "user_id": UUID(int=1)},
            )
            conn.execute(
                text(
                    "insert into journal_entries(movement_id,account_id,delta_cents) values(:mid,:a,:debit),(:mid,:b,:credit)"
                ),
                {
                    "a": UUID(int=11),
                    "b": UUID(int=12),
                    "mid": mid,
                    "debit": -value,
                    "credit": value,
                },
            )
        conn.execute(
            text(
                "update accounts set balance_cents=opening_cents+case when opening_cents=10000 then -23 else 23 end where kind='customer'"
            )
        )
    try:
        first = (await api.get(HISTORY + "?limit=1", headers=alice)).json()
        entry = first["items"][0]
        assert set(entry) == {
            "entry_id",
            "movement_id",
            "kind",
            "delta_cents",
            "currency",
            "created_at",
        }
        assert entry["delta_cents"] == -12 and first["next_before_id"] == entry["entry_id"]
        cursor = f"?limit=1&before_id={entry['entry_id']}"
        last = (await api.get(HISTORY + cursor, headers=alice)).json()
        assert last["next_before_id"] is None and last["items"][0]["delta_cents"] == -11
        denied(await api.get(HISTORY + cursor, headers=bob), 404)
        denied(await api.get(f"/api/v1/accounts/{UUID(int=13)}", headers=alice), 404)
        for invalid in (
            "limit=101",
            "limit=0",
            "before_id=-1",
            "before_id=9223372036854775808",
            "limit=1&limit=2",
            "role=admin",
        ):
            assert (await api.get(HISTORY + "?" + invalid, headers=alice)).status_code == 422
    finally:
        with engines[0].begin() as conn:
            conn.execute(text("delete from journal_entries"))
            conn.execute(text("delete from movements"))
            conn.execute(text("update accounts set balance_cents=opening_cents"))


@pytest.mark.anyio
async def test_other_buckets(api, engines, fixed_window):
    from secrets import token_bytes

    from sentinel.domain.access import Limited
    from sentinel.security.quota import consume

    key = token_bytes(32)
    for i in range(20):
        consume(engines[1], key, "client", str(i))
    with pytest.raises(Limited):
        consume(engines[1], key, "client", "next")
    for i in range(79):
        consume(engines[1], key, str(i), str(i))
    with pytest.raises(Limited):
        consume(engines[1], key, "last", "last")


@pytest.mark.anyio
async def test_concurrent_quota(api, engines, fixed_window):
    from concurrent.futures import ThreadPoolExecutor
    from secrets import token_bytes

    from sentinel.domain.access import Limited
    from sentinel.security.quota import consume

    key = token_bytes(32)

    def attempt(i):
        try:
            consume(engines[1], key, str(i), "alice")
        except Limited:
            return False
        return True

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(attempt, range(10))) == 5
