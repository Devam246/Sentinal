"""Real loopback HTTP and separate PostgreSQL verification connections."""

import socket
import time
from concurrent.futures import ThreadPoolExecutor
from secrets import token_hex
from threading import Thread
from uuid import UUID

import httpx
import pytest
import uvicorn
from sqlalchemy import text

from sentinel.main import create_app
from sentinel.persistence.database import build_engine
from sentinel.persistence.reconcile import reconcile

A, B, T = UUID(int=11), UUID(int=12), UUID(int=13)
URL = "/api/v1/transfers"
MAX = 1_000_000_000_000


@pytest.fixture(scope="module")
def server(engines, credentials):
    owner, base, _ = engines
    with owner.begin() as conn:
        assert conn.scalar(text("select current_database()")) == "sentinel_test"
        conn.execute(text("delete from login_windows"))
    runtime = build_engine(base.url, 3, 5)
    with runtime.connect() as conn:
        assert conn.scalar(text("SHOW transaction_isolation")) == "read committed"
    with pytest.MonkeyPatch.context() as env, socket.socket() as sock:
        env.setenv("SENTINEL_JWT_KEY", token_hex(32))
        env.setenv("SENTINEL_LIMITER_KEY", token_hex(32))
        sock.bind(("127.0.0.1", 0))
        config = uvicorn.Config(
            create_app(engine=runtime),
            access_log=False,
            log_level="error",
            ws="none",
            proxy_headers=False,
        )
        service = uvicorn.Server(config)
        thread = Thread(target=service.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not service.started:
                assert time.monotonic() < deadline and thread.is_alive()
                time.sleep(0.01)
            with httpx.Client(
                base_url=f"http://127.0.0.1:{sock.getsockname()[1]}", trust_env=False, timeout=15
            ) as client:
                headers = {}
                for name, password in credentials.items():
                    result = client.post(
                        "/api/v1/auth/login", json={"username": name, "password": password}
                    )
                    assert result.status_code == 200
                    headers[name] = {"Authorization": "Bearer " + result.json()["access_token"]}
                yield client, headers, runtime
        finally:
            service.should_exit = True
            thread.join(10)
            runtime.dispose()


def reset(owner, opening=5000):
    with owner.begin() as c:
        assert c.scalar(text("select current_database()")) == "sentinel_test"
        c.execute(text("delete from audit_events where action='transfer'"))
        c.execute(text("delete from idempotency_records"))
        c.execute(text("delete from journal_entries"))
        c.execute(text("delete from movements"))
        c.execute(text("update users set active=true"))
        c.execute(
            text(
                """update accounts set status='active',opening_cents=:n,balance_cents=:n where id=:b"""
            ),
            {"n": opening, "b": B},
        )
        c.execute(
            text("update accounts set status='active',balance_cents=opening_cents where id<>:b"),
            {"b": B},
        )


@pytest.fixture
def send(server, engines):
    client, headers, _ = server

    def post(amount="10.00", key=None, to=B, actor="alice", extra=None):
        body = {
            "amount": amount,
            "recipient_account_id": str(to),
            "currency": "USD",
            **(extra or {}),
        }
        h = dict(headers.get(actor, {}))
        if key is not False:
            h["Idempotency-Key"] = token_hex(16) if key is None else key
        return client.post(URL, json=body, headers=h)

    yield post
    reset(engines[0])


def check(engines, delta=0, count=0, opening=5000):
    reader = engines[2]
    assert reconcile(reader) == []
    with reader.connect() as c:
        assert dict(c.execute(text("select id,balance_cents from accounts")).all()) == {
            A: 10000 - delta,
            B: opening + delta,
            T: 100000000,
        }
        assert c.scalar(text("select count(*) from movements")) == count
        assert c.scalar(text("select count(*) from journal_entries")) == count * 2
        assert c.scalar(text("select count(*) from idempotency_records")) == count
        assert (
            c.scalar(
                text(
                    "select count(*) from audit_events where action='transfer' and outcome='success'"
                )
            )
            == count
        )
        rows = c.execute(
            text("""select m.id,m.amount_cents,e.request_id from movements m
        join idempotency_records i on i.movement_id=m.id and i.actor_user_id=m.created_by and i.http_status=201
        join audit_events e on e.target_id=m.id and e.target_type='movement' and e.actor_user_id=m.created_by
        and e.action='transfer' and e.outcome='success'""")
        ).all()
        assert len(rows) == len({r.id for r in rows}) == count
        return rows


def test_success_and_replay(send, engines):
    key = token_hex(16)
    first = send(key=key)
    assert first.status_code == 201 and "Idempotency-Replayed" not in first.headers
    (row,) = check(engines, 1000, 1)
    assert row.request_id == UUID(first.headers["X-Request-ID"])
    assert first.json() == {
        "movement_id": str(row.id),
        "amount_cents": 1000,
        "currency": "USD",
        "status": "posted",
    }
    replay = send("10", key)
    assert (
        replay.status_code == 201
        and replay.headers["Idempotency-Replayed"] == "true"
        and replay.json() == first.json()
    )
    check(engines, 1000, 1)
    for terms in ({"amount": "11"}, {"to": T}):
        changed = send(key=key, **terms)
        assert changed.status_code == 409 and changed.json()["error"]["code"] == "INTENT_CONFLICT"
        check(engines, 1000, 1)
    assert send().status_code == 201
    check(engines, 2000, 2)
    assert send(actor="bob", to=A, key=key).status_code == 201
    check(engines, 1000, 3)


def test_full_balance_replay_and_history(send, engines, server):
    client, headers, _ = server
    key = token_hex(16)
    first = send("100.00", key)
    assert first.status_code == 201
    check(engines, 10000, 1)
    replay = send("100.0", key)
    assert replay.status_code == 201 and replay.json() == first.json()
    assert replay.headers["Idempotency-Replayed"] == "true"
    for account, actor, delta in ((A, "alice", -10000), (B, "bob", 10000)):
        page = client.get(f"/api/v1/accounts/{account}/transactions", headers=headers[actor])
        (entry,) = page.json()["items"]
        assert entry["movement_id"] == first.json()["movement_id"] and entry["delta_cents"] == delta
    check(engines, 10000, 1)


def test_funds_rejection_does_not_consume_key(send, engines):
    key = token_hex(16)
    assert send("101", key).json()["error"]["code"] == "INSUFFICIENT_FUNDS"
    check(engines)
    assert send("1", actor="bob", to=A).status_code == 201
    check(engines, -100, 1)
    result = send("101", key)
    assert result.status_code == 201 and "Idempotency-Replayed" not in result.headers
    check(engines, 10000, 2)


@pytest.mark.parametrize(
    ("args", "status"),
    [
        ({"actor": None}, 401),
        ({"actor": "admin"}, 403),
        ({"amount": "100.01"}, 409),
        ({"to": UUID(int=666)}, 404),
        ({"to": T}, 404),
        ({"to": A}, 422),
        ({"key": False}, 400),
        ({"key": "short"}, 400),
        ({"key": "@" * 32}, 400),
        ({"extra": {"source_account_id": str(B)}}, 422),
        ({"extra": {"currency": "EUR"}}, 422),
        ({"amount": 0.1}, 422),
        ({"amount": True}, 422),
        ({"amount": "1.001"}, 422),
        ({"amount": "0"}, 422),
        ({"amount": "-1"}, 422),
        ({"amount": "1000000.01"}, 422),
        ({"amount": "1e2"}, 422),
        ({"to": "not-a-uuid"}, 422),
        ({"key": "Z" * 129}, 400),
    ],
)
def test_rejected(send, engines, args, status):
    response = send(**args)
    assert response.status_code == status
    assert set(response.json()["error"]) == {"code", "message", "request_id"}
    assert str(B) not in response.text
    check(engines)


@pytest.mark.parametrize(
    ("sql", "status"),
    [
        ("update accounts set status='frozen' where opening_cents=10000", 409),
        ("update accounts set status='frozen' where opening_cents=5000", 404),
        ("update users set active=false where username_normalized='bob'", 404),
    ],
)
def test_eligibility(send, engines, sql, status):
    with engines[0].begin() as c:
        c.execute(text(sql))
    assert send().status_code == status
    check(engines)


def test_wire_contract(send, server, engines):
    client, headers, _ = server
    key = ("Idempotency-Key", token_hex(16))
    h = [*headers["alice"].items(), key, key]
    assert (
        client.post(
            URL, headers=h, json={"amount": "1", "currency": "USD", "recipient_account_id": str(B)}
        ).status_code
        == 400
    )
    assert client.post(URL, content="{}", headers=headers["alice"]).status_code == 415
    assert (
        client.post(
            URL, content="{", headers={**headers["alice"], "Content-Type": "application/json"}
        ).status_code
        == 400
    )
    check(engines)


@pytest.mark.parametrize(
    ("table", "trigger"),
    [
        (
            "accounts",
            "BEFORE UPDATE ON accounts FOR EACH ROW WHEN (NEW.balance_cents>OLD.balance_cents)",
        ),
        ("movements", "BEFORE INSERT ON movements FOR EACH ROW"),
        (
            "journal_entries",
            "BEFORE INSERT ON journal_entries FOR EACH ROW WHEN (NEW.delta_cents>0)",
        ),
        ("idempotency_records", "BEFORE UPDATE ON idempotency_records FOR EACH ROW"),
        ("audit_events", "BEFORE INSERT ON audit_events FOR EACH ROW"),
        ("audit_events", "AFTER INSERT ON audit_events DEFERRABLE INITIALLY DEFERRED FOR EACH ROW"),
    ],
)
def test_database_rejection(send, engines, table, trigger):
    owner = engines[0]
    key = token_hex(16)
    with owner.begin() as c:
        assert c.scalar(text("select current_database()")) == "sentinel_test"
        c.exec_driver_sql("""CREATE FUNCTION reject_write() RETURNS trigger LANGUAGE plpgsql AS $$
             BEGIN RAISE EXCEPTION 'test-only write failure' USING ERRCODE='23514'; END $$""")
        kind = "CONSTRAINT" if trigger.startswith("AFTER") else ""
        c.exec_driver_sql(
            f"CREATE {kind} TRIGGER reject_write {trigger} EXECUTE FUNCTION reject_write()"
        )
    try:
        failure = send(key=key)
        assert failure.status_code == 500 and "test-only" not in failure.text
        check(engines)
    finally:
        with owner.begin() as c:
            c.exec_driver_sql(f"DROP TRIGGER reject_write ON {table}")
            c.exec_driver_sql("DROP FUNCTION reject_write()")
    assert send(key=key).status_code == 201
    check(engines, 1000, 1)


@pytest.mark.parametrize("state", ["40001", "40P01"])
def test_retry_aborted_transaction(send, engines, state):
    # PostgreSQL sequences survive rollback. Inject the named SQLSTATE on the first attempt only.
    owner = engines[0]
    with owner.begin() as c:
        c.exec_driver_sql("CREATE SEQUENCE attempt_counter")
        c.exec_driver_sql("GRANT USAGE ON SEQUENCE attempt_counter TO sentinel_runtime")
        c.exec_driver_sql(f"""CREATE FUNCTION abort_once() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN IF nextval('attempt_counter')=1 THEN RAISE EXCEPTION 'abort' USING ERRCODE='{state}'; END IF;
            RETURN NEW; END $$""")
        c.exec_driver_sql(
            "CREATE TRIGGER abort_once BEFORE INSERT ON audit_events FOR EACH ROW EXECUTE FUNCTION abort_once()"
        )
    try:
        assert send().status_code == 201
        check(engines, 1000, 1)
        with owner.connect() as c:
            assert c.scalar(text("select last_value from attempt_counter")) == 2
    finally:
        with owner.begin() as c:
            c.exec_driver_sql("DROP TRIGGER abort_once ON audit_events")
            c.exec_driver_sql("DROP FUNCTION abort_once()")
            c.exec_driver_sql("DROP SEQUENCE attempt_counter")


def test_lock_timeout(send, engines):
    key = token_hex(16)
    with engines[0].connect() as c:
        c.execute(text("select id from accounts where id=:id for update"), {"id": A})
        assert send(key=key).status_code == 503
        check(engines)
    assert send(key=key).status_code == 201
    check(engines, 1000, 1)


@pytest.mark.parametrize("committed", [True, False])
def test_uncertain_commit(send, engines, server, monkeypatch, committed):
    from psycopg import OperationalError

    dialect = server[2].dialect
    original = dialect.do_commit
    key = token_hex(16)

    def lose_confirmation(connection):
        monkeypatch.setattr(dialect, "do_commit", original)
        if committed:
            original(connection)
        else:
            connection.rollback()
        raise OperationalError("simulated lost acknowledgement")

    monkeypatch.setattr(dialect, "do_commit", lose_confirmation)
    outcome = send(key=key)
    if committed:
        assert outcome.status_code == 201 and outcome.headers["Idempotency-Replayed"] == "true"
        check(engines, 1000, 1)
    else:
        assert outcome.status_code == 503 and outcome.json()["error"]["code"] == "OUTCOME_UNKNOWN"
        check(engines)
    assert send(key=key).status_code == 201
    check(engines, 1000, 1)


def race(pool, engines, send, commands):
    # Force contention, then observe actual PostgreSQL waiters, not just client start times.
    owner, observer, _ = engines
    with (
        owner.connect() as gate,
        observer.connect().execution_options(isolation_level="AUTOCOMMIT") as monitor,
    ):
        gate.execute(text("select id from accounts where id=:id for update"), {"id": A})
        futures = [pool.submit(send, **cmd) for cmd in commands]
        end = time.monotonic() + 3
        while True:
            waiting = monitor.scalar(
                text("""select count(*) from pg_stat_activity where
                datname=current_database() and usename=current_user and state='active'
                and wait_event_type='Lock'""")
            )
            if waiting >= 2:
                break
            assert time.monotonic() < end, "no verified overlap"
            time.sleep(0.005)
    return [f.result() for f in futures]


def test_conflicting_race(send, engines):
    key = token_hex(16)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = race(
            pool, engines, send, [{"key": key, "amount": "1"}, {"key": key, "amount": "2"}]
        )
    ok, conflict = sorted(results, key=lambda r: r.status_code)
    assert ok.status_code == 201 and conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "INTENT_CONFLICT"
    check(engines, ok.json()["amount_cents"], 1)


@pytest.mark.parametrize("scenario", ["full", "duplicate", "opposite", "ceiling"])
def test_concurrent_transfers(send, engines, scenario):
    with ThreadPoolExecutor(max_workers=10) as pool:
        for _ in range(20):
            opening = MAX - 1000 if scenario == "ceiling" else 5000
            reset(engines[0], opening)
            key = token_hex(16)
            commands = {
                "full": [{"amount": "100"}] * 10,
                "duplicate": [{"key": key}] * 10,
                "opposite": [{}, {"actor": "bob", "to": A}] * 5,
                "ceiling": [{}] * 10,
            }[scenario]
            responses = race(pool, engines, send, commands)
            success = [r for r in responses if r.status_code == 201]
            if scenario in {"full", "ceiling"}:
                assert len(success) == 1
                code = "INSUFFICIENT_FUNDS" if scenario == "full" else "BALANCE_LIMIT_EXCEEDED"
                assert all(
                    r.status_code == 409 and r.json()["error"]["code"] == code
                    for r in responses
                    if r.status_code != 201
                )
            else:
                assert len(success) == 10
            if scenario == "duplicate":
                assert sum(r.headers.get("Idempotency-Replayed") == "true" for r in success) == 9
                assert all(r.json() == success[0].json() for r in success)
            count = 10 if scenario == "opposite" else 1
            delta = {"full": 10000, "opposite": 0}.get(scenario, 1000)
            rows = check(engines, delta, count, opening)
            assert {str(r.id) for r in rows} == {r.json()["movement_id"] for r in success}
