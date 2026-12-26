"""Offline provisioning only. This module never runs in API startup."""

import os
from uuid import UUID

from alembic import command
from alembic.config import Config
from sqlalchemy import URL, Connection, Engine, create_engine, select, text

from sentinel.persistence.models import accounts, users
from sentinel.persistence.reconcile import reconcile


def database(role: str, *, testing: bool = False) -> Engine:
    name = "postgres" if role == "postgres" else f"sentinel_{role}"
    key = {"runtime": "SENTINEL_DB_PASSWORD", "postgres": "POSTGRES_PASSWORD"}.get(
        role, f"{role.upper()}_PASSWORD"
    )
    return create_engine(
        URL.create(
            "postgresql+psycopg",
            username=name,
            password=os.environ[key],
            host="pgtest" if testing else "db",
            database="sentinel_test" if testing else "sentinel",
        ),
        hide_parameters=True,
        connect_args={"connect_timeout": 5, "options": "-c timezone=UTC -c lock_timeout=3000"},
    )


def provision(*, testing: bool = False) -> None:
    from psycopg import sql

    admin = database("postgres", testing=testing)
    with admin.begin() as conn:
        for role in ("runtime", "migrator", "verifier") if testing else ("migrator", "verifier"):
            name = f"sentinel_{role}"
            if not conn.scalar(text("SELECT 1 FROM pg_roles WHERE rolname=:role"), {"role": name}):
                password = os.environ[
                    "SENTINEL_DB_PASSWORD" if role == "runtime" else f"{role.upper()}_PASSWORD"
                ]
                driver = conn.connection.driver_connection
                if driver is None:
                    raise RuntimeError("Missing driver connection")
                with driver.cursor() as cursor:
                    cursor.execute(
                        sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                            sql.Identifier(name), sql.Literal(password)
                        )
                    )
        db = "sentinel_test" if testing else "sentinel"
        conn.exec_driver_sql(f"REVOKE ALL ON DATABASE {db} FROM PUBLIC")
        conn.exec_driver_sql(
            f"GRANT CONNECT ON DATABASE {db} TO sentinel_migrator,sentinel_verifier,sentinel_runtime"
        )
        conn.exec_driver_sql("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        conn.exec_driver_sql("GRANT USAGE, CREATE ON SCHEMA public TO sentinel_migrator")
    admin.dispose()


def migrate(conn: Connection, *, downgrade: bool = False) -> None:
    if conn.scalar(text("select current_user")) != "sentinel_migrator":
        raise RuntimeError("Dedicated migration login required")
    config = Config("alembic.ini")
    config.attributes["connection"] = conn
    if downgrade:
        if conn.scalar(text("select current_database()")) != "sentinel_test":
            raise RuntimeError("Only disposable databases may be downgraded")
        command.downgrade(config, "base")
    else:
        command.upgrade(config, "head")


def seed(conn: Connection) -> None:
    """Stable fixture IDs. Refuse drift instead of rewriting an existing ledger."""
    identities = [
        (UUID(int=i), name, role)
        for i, (name, role) in enumerate(
            [("alice", "customer"), ("bob", "customer"), ("admin", "admin")], 1
        )
    ]
    balances = [
        (
            UUID(int=i + 10),
            UUID(int=i) if i < 3 else None,
            "customer" if i < 3 else "treasury",
            amount,
        )
        for i, amount in enumerate([10000, 5000, 100000000], 1)
    ]
    if conn.scalar(select(users.c.id).limit(1)) is None:
        for uid, name, role in identities:
            conn.execute(
                users.insert().values(
                    id=uid,
                    username_normalized=name,
                    role=role,
                    password_hash="!",  # noqa: S106 - disabled marker, no login credential
                )
            )
        for aid, owner, kind, amount in balances:
            conn.execute(
                accounts.insert().values(
                    id=aid,
                    owner_user_id=owner,
                    kind=kind,
                    opening_cents=amount,
                    balance_cents=amount,
                )
            )
    if (
        conn.execute(
            select(users.c.id, users.c.username_normalized, users.c.role).order_by(users.c.id)
        )
        .tuples()
        .all()
        != identities
        or conn.execute(
            select(
                accounts.c.id, accounts.c.owner_user_id, accounts.c.kind, accounts.c.opening_cents
            ).order_by(accounts.c.id)
        )
        .tuples()
        .all()
        != balances
    ):
        raise RuntimeError("Unexpected seed state. Refusing to reset existing data.")


if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["bootstrap"]:
        provision()
    elif sys.argv[1:] == ["upgrade"]:
        from sentinel.security.passwords import provision_passwords

        with database("migrator").begin() as connection:
            migrate(connection)
            seed(connection)
            provision_passwords(
                connection,
                {name: os.environ["DEMO_" + name.upper()] for name in ("alice", "bob", "admin")},
            )
            connection.execute(
                text("DELETE FROM login_windows WHERE window_start < now() - interval '1 day'")
            )
        if reconcile(database("verifier")):
            raise SystemExit("Reconciliation failed")
        print("Migration, seed and reconciliation passed")
    else:
        raise SystemExit("Expected bootstrap or upgrade")
