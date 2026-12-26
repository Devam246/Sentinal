"""Explicit pytest target. Runs only against a newly provisioned sentinel_test."""

import json
import platform
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, Lock
from time import perf_counter_ns
from uuid import UUID

from sqlalchemy import event, text

from .financial_lab import A, B, reset
from .test_loans import state
from .test_transfers import check

API = "/api/v1"
OUTPUT = Path("/tmp/benchmark.json")  # noqa: S108 - isolated disposable container


def test_benchmark(server, engines):
    client, headers, runtime = server
    owner = engines[0]
    with runtime.connect() as conn:
        settings = (
            conn.execute(
                text("""select current_database() as db,current_setting('server_version') as postgres,
            current_setting('transaction_isolation') as isolation,current_setting('lock_timeout') as lock_timeout,
            current_setting('statement_timeout') as statement_timeout""")
            )
            .mappings()
            .one()
        )
    assert settings["db"] == "sentinel_test"
    report = {
        "environment": {
            **settings,
            "python": platform.python_version(),
            "kernel": platform.release(),
            "architecture": platform.machine(),
            "workers": 1,
            "pool": runtime.pool.size(),
            "overflow": 0,
            "clients": 10,
        },
        "trials": [],
    }
    # This lock protects measurement counters only. No application work runs under it.
    meter = Lock()
    active = peak = 0
    times = defaultdict(list)
    errors = Counter()

    @event.listens_for(runtime, "checkout")
    def checkout(*args):
        nonlocal active, peak
        with meter:
            active += 1
            peak = max(peak, active)

    @event.listens_for(runtime, "checkin")
    def checkin(*args):
        nonlocal active
        with meter:
            active -= 1

    @event.listens_for(runtime, "before_cursor_execute")
    def start(conn, cursor, statement, parameters, context, many):
        context.started = perf_counter_ns()

    @event.listens_for(runtime, "after_cursor_execute")
    def end(conn, cursor, statement, parameters, context, many):
        elapsed = perf_counter_ns() - context.started
        category = (
            "lock"
            if "FOR UPDATE" in statement
            else "reserve"
            if "ON CONFLICT" in statement
            else "other"
        )
        with meter:
            times[category].append(elapsed)

    @event.listens_for(runtime, "handle_error")
    def error(ctx):
        with meter:
            errors[getattr(ctx.original_exception, "sqlstate", None) or "unknown"] += 1

    with ThreadPoolExecutor(max_workers=10) as pool:
        for scenario in ("read", "full", "duplicate", "approval", "opposite", "rollback"):
            if scenario == "rollback":
                with owner.begin() as db:
                    db.exec_driver_sql("""create function late_failure() returns trigger language plpgsql as $$
                        begin raise exception 'controlled failure' using errcode='23514'; end $$""")
                    db.exec_driver_sql("""create constraint trigger late_failure after insert on audit_events
                        deferrable initially deferred for each row execute function late_failure()""")
            for trial in range(20):
                reset(owner)
                path = API + "/transfers"
                if scenario == "approval":
                    loan = client.post(
                        API + "/loans",
                        headers={**headers["alice"], "Idempotency-Key": "benchmark_request"},
                        json={"amount": "25", "currency": "USD"},
                    )
                    assert loan.status_code == 201
                    path = API + "/admin/loans/" + loan.json()["loan_id"] + "/approve"
                calls = []
                for i in range(10):
                    reverse = scenario == "opposite" and i % 2 == 1
                    h = headers["bob" if reverse else "alice"]
                    if scenario == "read":
                        calls.append(client.build_request("GET", f"{API}/accounts/{A}", headers=h))
                    elif scenario == "approval":
                        calls.append(client.build_request("POST", path, headers=headers["admin"]))
                    else:
                        key = "benchmark_payment_" + str(0 if scenario == "duplicate" else i)
                        calls.append(
                            client.build_request(
                                "POST",
                                path,
                                headers={**h, "Idempotency-Key": key},
                                json={
                                    "recipient_account_id": str(A if reverse else B),
                                    "currency": "USD",
                                    "amount": "100" if scenario == "full" else "10",
                                },
                            )
                        )
                assert active == 0
                peak = 0
                errors.clear()
                times.clear()
                barrier = Barrier(10, timeout=10)

                def timed(request, barrier=barrier):
                    barrier.wait()
                    started = perf_counter_ns()
                    try:
                        response = client.send(request)
                    except Exception:
                        response = None
                    return response, round((perf_counter_ns() - started) / 1e6, 3)

                results = list(pool.map(timed, calls))
                statuses = [r.status_code if r is not None else 0 for r, _ in results]
                row = {
                    "scenario": scenario,
                    "round": trial + 1,
                    "peak": peak,
                    "status": statuses,
                    "ms": [ms for _, ms in results],
                    "sqlstates": dict(errors),
                    "sql_ms": {k: round(sum(v) / 1e6, 3) for k, v in times.items()},
                    "statements": {k: len(v) for k, v in times.items()},
                    "verified": False,
                }
                report["trials"].append(row)
                OUTPUT.write_text(json.dumps(report), encoding="utf8")
                assert peak >= 2 and active == 0
                expected = {
                    "read": [200] * 10,
                    "full": [201] + [409] * 9,
                    "duplicate": [201] * 10,
                    "approval": [200] + [409] * 9,
                    "opposite": [201] * 10,
                    "rollback": [500] * 10,
                }
                assert sorted(statuses) == expected[scenario]
                assert errors == ({"23514": 10} if scenario == "rollback" else {})
                for response, _ in results:
                    if response.status_code >= 400:
                        assert (
                            response.json()["error"]["code"]
                            == {
                                "full": "INSUFFICIENT_FUNDS",
                                "approval": "LOAN_NOT_PENDING",
                                "rollback": "INTERNAL_ERROR",
                            }[scenario]
                        )
                    elif scenario == "read":
                        assert response.json()["balance_cents"] == 10000
                if scenario == "approval":
                    state(engines, funded=1)
                else:
                    delta, count = {
                        "full": (10000, 1),
                        "duplicate": (1000, 1),
                        "opposite": (0, 10),
                    }.get(scenario, (0, 0))
                    rows = check(engines, delta, count)
                    assert {r.id for r in rows} == {
                        UUID(r.json()["movement_id"]) for r, _ in results if r.status_code == 201
                    }
                if scenario == "duplicate":
                    assert (
                        sum(r.headers.get("Idempotency-Replayed") == "true" for r, _ in results)
                        == 9
                    )
                row["verified"] = True
                OUTPUT.write_text(json.dumps(report), encoding="utf8")
