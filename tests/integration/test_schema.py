import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from sentinel.persistence.database import unit_of_work
from sentinel.persistence.models import metadata
from sentinel.persistence.reconcile import reconcile


def test_schema_and_seed(engines):
    owner, _, reader = engines
    with owner.connect() as conn:
        assert not compare_metadata(MigrationContext.configure(conn), metadata)
        assert conn.scalar(text("select version_num from alembic_version")) == "0001"
    with reader.connect() as conn:
        assert conn.execute(
            text("select username_normalized,role from users order by 1")
        ).all() == [("admin", "admin"), ("alice", "customer"), ("bob", "customer")]
        assert conn.execute(text("select kind,balance_cents from accounts order by id")).all() == [
            ("customer", 10000),
            ("customer", 5000),
            ("treasury", 100000000),
        ]
    assert reconcile(reader) == []


@pytest.mark.parametrize(
    ("sql", "code"),
    [
        ("update accounts set balance_cents=-1", "23514"),
        ("update accounts set balance_cents=1000000000001", "23514"),
        (
            "insert into sessions(user_id,expires_at) values(gen_random_uuid(),now()+interval '10 minutes')",
            "23503",
        ),
        ("insert into sessions(user_id,expires_at) select id,now() from users", "23514"),
        (
            "insert into loans(account_id,requested_cents) select id,0 from accounts where kind='customer'",
            "23514",
        ),
        ("insert into loans(account_id,requested_cents) select id,NULL from accounts", "23502"),
        (
            "insert into loans(account_id,requested_cents,status) select id,1,'approved' from accounts",
            "23514",
        ),
        (
            "insert into movements(kind,source_account_id,destination_account_id,amount_cents,created_by) select 'transfer',id,id,1,owner_user_id from accounts where kind='customer'",
            "23514",
        ),
        ("insert into login_windows values ('client', repeat('a',64),now(),-1)", "23514"),
        (
            "insert into audit_events(request_id,action,outcome) values(gen_random_uuid(),'unknown','success')",
            "23514",
        ),
        (
            "insert into login_windows select 'global',repeat('b',64),now(),0 from generate_series(1,2)",
            "23505",
        ),
    ],
)
def test_constraints(db, sql, code):
    with pytest.raises(IntegrityError) as exc:
        db.execute(text(sql))
    assert exc.value.orig.sqlstate == code


@pytest.mark.parametrize(
    "sql",
    [
        "update accounts set opening_cents=0",
        "update accounts set owner_user_id=NULL",
        "update users set role='admin'",
        "delete from audit_events",
        "update journal_entries set delta_cents=1",
        "delete from movements",
        "create table forbidden(id int)",
        "delete from alembic_version",
        "set role sentinel_migrator",
        "truncate accounts cascade",
    ],
)
def test_runtime_denied(db, sql):
    with pytest.raises(DBAPIError) as exc:
        db.execute(text(sql))
    assert exc.value.orig.sqlstate == "42501"


def test_reader_restricted(engines):
    for statement in ("select password_hash from users", "update accounts set balance_cents=0"):
        with engines[2].connect() as conn, pytest.raises(DBAPIError) as exc:
            conn.execute(text(statement))
        assert exc.value.orig.sqlstate == "42501"


def test_rollback_and_commit(engines):
    runtime = engines[1]
    with pytest.raises(RuntimeError), unit_of_work(runtime) as session:
        session.execute(text("update accounts set balance_cents=0"))
        raise RuntimeError
    assert reconcile(engines[2]) == []
    with unit_of_work(runtime) as session:
        sid = session.scalar(
            text(
                "insert into sessions(user_id,expires_at) select id,now()+interval '15 min' from users limit 1 returning id"
            )
        )

    with unit_of_work(runtime) as session:
        assert session.scalar(
            text("update sessions set revoked_at=now() where id=:id returning revoked_at"),
            {"id": sid},
        )
    with pytest.raises(IntegrityError), unit_of_work(runtime) as session:
        session.execute(text("update sessions set revoked_at=null where id=:id"), {"id": sid})


@pytest.mark.parametrize(
    ("statement", "code"),
    [
        (
            "insert into accounts(kind, opening_cents,balance_cents) values ('treasury',1,1)",
            "23505",
        ),
        ("insert into accounts(kind,opening_cents,balance_cents) values('customer',1,1)", "23514"),
        (
            "insert into accounts(kind,owner_user_id,opening_cents,balance_cents) select kind,owner_user_id,0,0 from accounts where kind='customer'",
            "23505",
        ),
        (
            "insert into users(username_normalized,password_hash,role) values('alice','!','customer')",
            "23505",
        ),
        (
            "insert into sessions(user_id,expires_at) select id,now()+interval '16 minutes' from users",
            "23514",
        ),
        (
            "insert into loans(account_id,requested_cents,currency) select id,100,'EUR' from accounts",
            "23514",
        ),
        (
            "insert into loans(account_id,requested_cents) select id,100000001 from accounts",
            "23514",
        ),
    ],
)
def test_owner_constraints(engines, statement, code):
    with engines[0].connect() as conn, pytest.raises(IntegrityError) as exc:
        conn.execute(text(statement))
    assert exc.value.orig.sqlstate == code


RESERVE = """insert into idempotency_records(actor_user_id,operation,key,request_hash)
select id,'transfer',repeat('k',16),repeat('a',64) from users where username_normalized='alice'"""
POST = """insert into movements(kind,source_account_id,destination_account_id,amount_cents,created_by)
select 'transfer',a.id,b.id,25,a.owner_user_id from accounts a,accounts b
where a.opening_cents=10000 and b.opening_cents=5000 returning id"""


@pytest.mark.parametrize(
    "statement",
    [
        RESERVE,
        POST,
        "update accounts set balance_cents=balance_cents+1",
        """insert into loans(account_id,requested_cents,status,approved_at,approved_by)
       select a.id,5,'approved',now(),u.id from accounts a,users u where a.kind='customer' and u.role='admin'""",
    ],
)
def test_commit_rejects_incomplete_state(engines, statement):
    executed = False
    with pytest.raises(IntegrityError) as exc, unit_of_work(engines[1]) as session:
        session.execute(text(statement))
        executed = True
    assert executed and exc.value.orig.sqlstate == "23514"
    assert reconcile(engines[2]) == []


def test_intent_scope(db):
    db.execute(text(RESERVE))
    db.execute(text(RESERVE.replace("'transfer'", "'loan_request'")))
    db.execute(text(RESERVE.replace("'alice'", "'bob'")))
    with pytest.raises(IntegrityError) as exc:
        db.execute(text(RESERVE))
    assert exc.value.orig.sqlstate == "23505"


def post_entries(db, mid, amount):
    db.execute(
        text("""insert into journal_entries(movement_id,account_id,delta_cents)
      select id,source_account_id,-cast(:amount as bigint) from movements where id=:mid
      union all select id,destination_account_id,:amount from movements where id=:mid"""),
        {"mid": mid, "amount": amount},
    )
    db.execute(
        text("""update accounts a set balance_cents=balance_cents+j.delta_cents
      from journal_entries j where j.account_id=a.id and j.movement_id=:mid"""),
        {"mid": mid},
    )


def test_transfer_fixture_and_terminal_intent(db):
    db.execute(text(RESERVE))
    mid = db.scalar(text(POST))
    post_entries(db, mid, 25)
    db.execute(
        text("update idempotency_records set http_status=201,movement_id=:mid"), {"mid": mid}
    )
    db.execute(
        text("""insert into audit_events(request_id,actor_user_id,action,outcome)
        select gen_random_uuid(),created_by,'transfer','success' from movements where id=:mid"""),
        {"mid": mid},
    )
    db.execute(text("set constraints all immediate"))
    assert db.scalar(text("select balance_cents from accounts where opening_cents=10000")) == 9975
    with pytest.raises(IntegrityError):
        db.execute(text("update idempotency_records set http_status=null,movement_id=null"))


def test_offsetting_wrong_amount(db):
    post_entries(db, db.scalar(text(POST)), 24)
    with pytest.raises(IntegrityError, match="invalid posting"):
        db.execute(text("set constraints all immediate"))


def test_funding_fixture(db):
    lid = db.scalar(
        text(
            "insert into loans(account_id,requested_cents) select id,25 from accounts where opening_cents=5000 returning id"
        )
    )
    db.execute(
        text("""update loans set status='approved',approved_at=now(),
      approved_by=(select id from users where role='admin') where id=:lid"""),
        {"lid": lid},
    )
    funding = text("""insert into movements(kind,source_account_id,destination_account_id,amount_cents,created_by,loan_id)
        select 'loan_disbursement',a.id,l.account_id,l.requested_cents,l.approved_by,l.id
        from accounts a,loans l where a.kind='treasury' and l.id=:lid returning id""")
    post_entries(db, db.scalar(funding, {"lid": lid}), 25)
    db.execute(text("set constraints all immediate"))
    with pytest.raises(IntegrityError) as exc:
        db.execute(funding, {"lid": lid})
    assert exc.value.orig.sqlstate == "23505"
