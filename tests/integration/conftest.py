import os
from secrets import token_hex

import pytest
from sqlalchemy import inspect, text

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
