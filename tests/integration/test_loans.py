"""Loan workflow over loopback HTTP, checked on independent database connections."""

from concurrent.futures import ThreadPoolExecutor
from secrets import token_hex
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from sentinel.persistence.reconcile import reconcile

from .financial_lab import A, B, race, reset

LOANS = "/api/v1/loans"
QUEUE = "/api/v1/admin/loans"
AUDIT = "/api/v1/admin/audit"
T = UUID(int=13)
ADMIN = UUID(int=3)


@pytest.fixture
def api(server, engines):
    client, headers, _ = server

    def call(path=LOANS, actor="alice", amount="25.00", key=None, **kwargs):
        h = dict(headers.get(actor, {}))
        if path == LOANS:
            if key is not False:
                h["Idempotency-Key"] = key or token_hex(16)
            kwargs.setdefault("json", {"amount": amount, "currency": "USD"})
        method = "POST" if path == LOANS or path.endswith("/approve") else "GET"
        return client.request(method, path, headers=h, **kwargs)

    yield call
    reset(engines[0])


def approve(lid):
    return f"{QUEUE}/{lid}/approve"


def state(engines, requested=1, funded=0, treasury=100000000, borrower=A, opening=5000):
    assert reconcile(engines[2]) == []
    with engines[2].connect() as c:
        expected = {A: 10000, B: opening, T: treasury - funded * 2500}
        expected[borrower] += funded * 2500
        assert dict(c.execute(text("select id,balance_cents from accounts")).all()) == expected
        assert c.scalar(text("select count(*) from loans")) == requested
        assert (
            c.scalar(
                text(
                    "select count(*) from loans where status='approved' and approved_at is not null and approved_by=:admin"
                ),
                {"admin": ADMIN},
            )
            == funded
        )
        assert (
            c.scalar(
                text(
                    "select count(*) from loans where status='pending' and approved_at is null and approved_by is null"
                )
            )
            == requested - funded
        )
        assert c.scalar(text("select count(*) from movements")) == funded
        assert c.scalar(text("select count(*) from journal_entries")) == funded * 2
        assert c.scalar(text("select count(*) from idempotency_records")) == requested
        assert (
            c.scalar(
                text("""select count(*) from loans l join accounts a on l.account_id=a.id
            join idempotency_records i on i.loan_id=l.id and i.actor_user_id=a.owner_user_id and i.http_status=201
            join audit_events e on e.target_id=l.id and e.target_type='loan' and e.actor_user_id=a.owner_user_id
            where e.action='loan_request' and e.outcome='success'""")
            )
            == requested
        )
        assert (
            c.scalar(
                text(
                    "select count(*) from audit_events where action='loan_approval' and outcome='success'"
                )
            )
            == funded
        )
        assert (
            c.scalar(
                text("""select count(*) from movements m join audit_events e on e.target_id=m.loan_id
            where m.kind='loan_disbursement' and m.source_account_id=:t and m.destination_account_id=:b
            and m.amount_cents=2500 and m.created_by=:admin and e.actor_user_id=m.created_by
            and e.target_type='loan' and e.action='loan_approval' and e.outcome='success'"""),
                {"t": T, "b": borrower, "admin": ADMIN},
            )
            == funded
        )


def test_lifecycle(api, engines):
    key = token_hex(16)
    submitted = api(key=key)
    assert submitted.status_code == 201
    lid = submitted.json()["loan_id"]
    assert submitted.json() == {
        "loan_id": lid,
        "amount_cents": 2500,
        "currency": "USD",
        "status": "pending",
    }
    state(engines)
    assert api(f"{LOANS}/{lid}").json()["approved_at"] is None
    assert api(QUEUE, "admin").json()["items"][0]["loan_id"] == lid
    assert api(key=key, amount="26").json()["error"]["code"] == "INTENT_CONFLICT"
    result = api(approve(lid), "admin")
    assert result.status_code == 200
    state(engines, funded=1)
    detail = api(f"{LOANS}/{lid}").json()
    assert detail["status"] == "approved" and detail["approved_at"]
    assert api(QUEUE, "admin").json()["items"] == []
    (item,) = api(f"{QUEUE}?loan_id={lid}", "admin").json()["items"]
    assert item["movement_id"] == result.json()["movement_id"] and item["account_id"] == str(A)
    repeat = api(approve(lid), "admin")
    assert repeat.status_code == 409 and repeat.json()["error"]["code"] == "LOAN_NOT_PENDING"
    replay = api(key=key, amount="25")
    assert replay.status_code == 201 and replay.json() == submitted.json()
    assert replay.headers["Idempotency-Replayed"] == "true"
    events = api(AUDIT, "admin").json()["items"]
    event = next(e for e in events if e["request_id"] == result.headers["x-request-id"])
    assert event["action"] == "loan_approval" and event["target_id"] == lid
    assert set(event) == {
        "id",
        "request_id",
        "actor_user_id",
        "action",
        "outcome",
        "target_type",
        "target_id",
        "reason_code",
        "created_at",
    }
    state(engines, funded=1)


@pytest.mark.parametrize("actor", [None, "alice", "bob", "admin"])
def test_policy(api, engines, actor):
    lid = api().json()["loan_id"]
    for path in (LOANS, f"{LOANS}/{lid}", QUEUE, AUDIT, approve(lid)):
        if not actor:
            status = 401
        elif path in (LOANS, f"{LOANS}/{lid}"):
            status = (
                403
                if actor == "admin"
                else 201
                if path == LOANS
                else 200
                if actor == "alice"
                else 404
            )
        else:
            status = 200 if actor == "admin" else 403
        response = api(path, actor)
        assert response.status_code == status
        if status >= 400:
            assert set(response.json()) == {"error"} and set(response.json()["error"]) == {
                "code",
                "message",
                "request_id",
            }
            assert all(
                value not in response.text
                for value in (lid, str(A), "pending", "amount_cents", "approved_by")
            )
    state(engines, 1 + int(actor in ("alice", "bob")), int(actor == "admin"))


def test_input(api, engines):
    for params in (
        {"amount": "-1"},
        {"amount": "0.001"},
        {"amount": 1.0},
        {"amount": "0"},
        {"json": {"amount": "1", "currency": "USD", "account_id": str(B)}},
    ):
        assert api(**params).status_code == 422
    assert api(key=False).status_code == 400
    state(engines, 0)
    lid = api().json()["loan_id"]
    for field in ("account_id", "borrower", "amount", "approved_by"):
        assert api(approve(lid), "admin", json={field: "1"}).status_code == 400
        assert api(approve(lid), "admin", params={field: "1"}).status_code == 422
    assert api(approve(uuid4()), "admin").status_code == 404
    assert api(f"{LOANS}/{uuid4()}").status_code == 404
    for query in ("status=paid", "limit=0", "limit=101", "limit=1&limit=2", "bogus=x"):
        assert api(QUEUE + "?" + query, "admin").status_code == 422
    state(engines)


def test_queue_cursor(api, engines):
    ids = [api().json()["loan_id"] for _ in range(3)]
    first = api(QUEUE + "?limit=1", "admin").json()
    assert first["next_before_id"] == ids[-1]
    assert api(approve(ids[-1]), "admin").status_code == 200
    second = api(QUEUE + "?limit=2&before_id=" + ids[-1], "admin").json()
    assert [r["loan_id"] for r in second["items"]] == ids[1::-1] and second[
        "next_before_id"
    ] is None
    state(engines, 3, 1)


@pytest.mark.parametrize("reason", ["treasury", "capacity", "frozen", "inactive"])
def test_ineligible(api, engines, reason):
    money = 2499 if reason == "treasury" else 100000000
    opening = 10**12 if reason == "capacity" else 5000
    reset(engines[0], opening, money)
    lid = api(actor="bob").json()["loan_id"]
    with engines[0].begin() as c:
        if reason == "frozen":
            c.execute(text("update accounts set status='frozen' where id=:id"), {"id": B})
        if reason == "inactive":
            c.execute(text("update users set active=false where username_normalized='bob'"))
    response = api(approve(lid), "admin")
    assert response.status_code == 409
    if reason == "frozen":
        assert api(actor="bob").status_code == 409
    state(engines, treasury=money, opening=opening)


@pytest.mark.parametrize("action", ["loan_request", "loan_approval"])
def test_audit_rollback(api, engines, action):
    owner = engines[0]
    lid = api().json()["loan_id"] if action == "loan_approval" else None
    with owner.begin() as c:
        c.exec_driver_sql("""create function fail_loan() returns trigger language plpgsql as $$
          begin raise exception 'synthetic audit failure' using errcode='23514'; end $$""")
        c.exec_driver_sql("""create constraint trigger fail_loan after insert on audit_events
          deferrable initially deferred for each row execute function fail_loan()""")
    key = token_hex(16)
    try:
        failed = api(approve(lid), "admin") if lid else api(key=key)
        assert failed.status_code == 500 and "synthetic" not in failed.text
        state(engines, int(bool(lid)))
    finally:
        with owner.begin() as c:
            c.exec_driver_sql("drop trigger fail_loan on audit_events")
            c.exec_driver_sql("drop function fail_loan()")
    assert (api(approve(lid), "admin") if lid else api(key=key)).is_success
    state(engines, 1, int(bool(lid)))


@pytest.mark.parametrize("approval", [False, True])
def test_competing(api, engines, approval):
    with ThreadPoolExecutor(max_workers=10) as pool:
        for _ in range(20):
            reset(engines[0])
            cmd = (
                {"path": approve(api().json()["loan_id"]), "actor": "admin"}
                if approval
                else {"key": token_hex(16)}
            )
            results = race(pool, engines, api, [cmd] * 10)
            if approval:
                assert sorted(r.status_code for r in results) == [200] + [409] * 9
                assert all(
                    r.json()["error"]["code"] == "LOAN_NOT_PENDING"
                    for r in results
                    if r.status_code == 409
                )
            else:
                assert all(r.status_code == 201 and r.json() == results[0].json() for r in results)
                assert sum(r.headers.get("Idempotency-Replayed") == "true" for r in results) == 9
            state(engines, funded=int(approval))


def test_competing_distinct_loans(api, engines):
    reset(engines[0], treasury=2500)
    ids = [api(actor=name).json()["loan_id"] for name in ("alice", "bob")]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = race(
            pool, engines, api, [{"path": approve(lid), "actor": "admin"} for lid in ids], gate_id=T
        )
    assert sorted(r.status_code for r in responses) == [200, 409]
    state(engines, 2, 1, 2500, A if responses[0].is_success else B)


def test_db_rejects_direct_approval(api, engines):
    with pytest.raises(IntegrityError, match="must start pending"), engines[1].begin() as c:
        c.execute(
            text("""insert into loans(account_id,requested_cents,status,approved_at,approved_by)
            values(:a,2500,'approved',now(),:admin)"""),
            {"a": A, "admin": ADMIN},
        )
    state(engines, 0)


@pytest.mark.parametrize("committed", [True, False])
def test_approval_acknowledgement(api, engines, server, monkeypatch, committed):
    from psycopg import OperationalError

    lid = api().json()["loan_id"]
    dialect = server[2].dialect
    original = dialect.do_commit

    def interrupt(connection):
        monkeypatch.setattr(dialect, "do_commit", original)
        if committed:
            original(connection)
        else:
            connection.rollback()
        raise OperationalError("simulated lost approval acknowledgement")

    monkeypatch.setattr(dialect, "do_commit", interrupt)
    result = api(approve(lid), "admin")
    assert result.status_code == 503 and result.json()["error"]["code"] == "OUTCOME_UNKNOWN"
    state(engines, funded=int(committed))
    (item,) = api(f"{QUEUE}?loan_id={lid}", "admin").json()["items"]
    assert bool(item["movement_id"]) == committed
    assert api(approve(lid), "admin").status_code == (409 if committed else 200)
    state(engines, funded=1)


def test_inactive_administrator(api, engines):
    lid = api().json()["loan_id"]
    with engines[0].begin() as c:
        c.execute(text("update users set active=false where id=:admin"), {"admin": ADMIN})
    for path in (QUEUE, AUDIT, approve(lid)):
        response = api(path, "admin")
        assert response.status_code == 401 and lid not in response.text
    state(engines)


def test_terminal_state(api, engines):
    lid = api().json()["loan_id"]
    assert api(approve(lid), "admin").status_code == 200
    with pytest.raises(IntegrityError, match="terminal state"), engines[1].begin() as c:
        c.execute(
            text("""update loans set status='pending', approved_by=null,approved_at=null
                          where id=:lid"""),
            {"lid": lid},
        )
    state(engines, funded=1)
