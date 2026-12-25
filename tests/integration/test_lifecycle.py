import pytest
from sqlalchemy import text

from sentinel.persistence.database import unit_of_work
from sentinel.persistence.lab import migrate, seed
from sentinel.persistence.reconcile import reconcile


def test_seed_drift_refused(engines):
    with engines[0].connect() as owner:
        owner.execute(
            text("update users set username_normalized='renamed' where username_normalized='alice'")
        )
        with pytest.raises(RuntimeError, match="Unexpected seed"):
            seed(owner)
        assert (
            owner.scalar(text("select count(*) from users where username_normalized='renamed'"))
            == 1
        )


def test_runtime_cannot_run_migrations(db):
    with pytest.raises(RuntimeError, match="Dedicated migration"):
        migrate(db)


def test_pending_loan_intent_visibility_and_rollback(engines):
    _, runtime, reader = engines
    with pytest.raises(RuntimeError, match="abort fixture"), unit_of_work(runtime) as session:
        loan = session.scalar(
            text("""insert into loans(account_id,requested_cents)
            select id,500 from accounts where opening_cents=10000 returning id""")
        )
        session.execute(
            text("""insert into idempotency_records(actor_user_id,operation,key,request_hash,loan_id,http_status)
            select id,'loan_request',repeat('L',16),repeat('a',64),:loan,201
            from users where username_normalized='alice'"""),
            {"loan": loan},
        )
        session.execute(text("set constraints all immediate"))
        with reader.connect() as other:
            assert (
                other.scalar(text("select count(*) from loans where id=:loan"), {"loan": loan}) == 0
            )
        raise RuntimeError("abort fixture")
    with reader.connect() as other:
        assert other.scalar(text("select count(*) from loans where id=:loan"), {"loan": loan}) == 0
        assert (
            other.scalar(
                text("select count(*) from idempotency_records where loan_id=:loan"), {"loan": loan}
            )
            == 0
        )


def test_independent_snapshot_flags_drift(engines):
    owner, _, reader = engines
    # Non-financial fixture anomaly, visible only in the private test cluster.
    with owner.begin() as conn:
        uid = conn.scalar(
            text("""insert into users(username_normalized,password_hash,role)
            values('unpaired','!','customer') returning id""")
        )
    try:
        assert reconcile(reader) == ["ownership"]
    finally:
        with owner.begin() as conn:
            conn.execute(text("delete from users where id=:uid"), {"uid": uid})
    assert reconcile(reader) == []
