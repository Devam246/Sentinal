import os
import socket
import time
from secrets import token_hex
from threading import Thread

import httpx
import pytest
import uvicorn
from sqlalchemy import inspect, text

from sentinel.main import create_app
from sentinel.persistence.database import build_engine
from sentinel.persistence.lab import database, migrate, provision, seed
from sentinel.security.passwords import provision_passwords


@pytest.fixture(scope="session")
def credentials(engines):
    passwords = {name: token_hex(24) for name in ("alice", "bob", "admin")}
    with engines[0].begin() as conn:
        provision_passwords(conn, passwords)
    return passwords


@pytest.fixture(scope="session")
def engines():
    if os.environ.get("SENTINEL_TEST_DB") != "pgtest":
        pytest.fail("Run the PostgreSQL suite through the isolated Compose test service")
    for key in ("SENTINEL_DB_PASSWORD", "MIGRATOR_PASSWORD", "VERIFIER_PASSWORD"):
        os.environ[key] = token_hex(32)
    provision(testing=True)
    owner, runtime, reader = [
        database(role, testing=True) for role in ("migrator", "runtime", "verifier")
    ]
    with owner.begin() as conn:
        assert conn.scalar(text("SELECT current_database()")) == "sentinel_test"
        assert not inspect(conn).has_table("users")
        migrate(conn)
        assert inspect(conn).has_table("users")
        migrate(conn, downgrade=True)
        assert set(inspect(conn).get_table_names()) == {"alembic_version"}
        migrate(conn)
        seed(conn)
        seed(conn)
    yield owner, runtime, reader
    for engine in (owner, runtime, reader):
        engine.dispose()


@pytest.fixture
def db(engines):
    with engines[1].connect() as conn:
        yield conn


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
