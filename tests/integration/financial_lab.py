import time
from uuid import UUID

from sqlalchemy import text

A, B = UUID(int=11), UUID(int=12)


def reset(owner, opening=5000, treasury=100000000):
    with owner.begin() as c:
        assert c.scalar(text("select current_database()")) == "sentinel_test"
        c.execute(
            text(
                "delete from audit_events where action in ('transfer','loan_request','loan_approval')"
            )
        )
        c.execute(text("delete from idempotency_records"))
        c.execute(text("delete from journal_entries"))
        c.execute(text("delete from movements"))
        c.execute(text("delete from loans"))
        c.execute(
            text("update accounts set opening_cents=:n,balance_cents=:n where kind='treasury'"),
            {"n": treasury},
        )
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


def race(pool, engines, send, commands, gate_id=A):
    # Force contention, then observe actual PostgreSQL waiters, not just client start times.
    owner, observer, _ = engines
    with (
        owner.connect() as gate,
        observer.connect().execution_options(isolation_level="AUTOCOMMIT") as monitor,
    ):
        gate.execute(text("select id from accounts where id=:id for update"), {"id": gate_id})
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
