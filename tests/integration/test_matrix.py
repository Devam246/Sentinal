"""Each matrix cell has a new login context and real records to protect."""

from secrets import token_hex
from uuid import UUID

import pytest
from sqlalchemy import text

from sentinel.persistence.reconcile import reconcile
from tests.contract import ACTORS, POLICY

from .financial_lab import A, B, reset

T = UUID(int=13)
LOGIN = "/api/v1/auth/login"
TRANSFER = "/api/v1/transfers"
REQUEST = "/api/v1/loans"


@pytest.fixture
def cell(server, engines):
    client, headers, _ = server
    reset(engines[0])
    with engines[0].begin() as c:
        c.execute(text("delete from login_windows"))
    h = {**headers["alice"], "Idempotency-Key": token_hex(16)}
    loan = client.post(REQUEST, headers=h, json={"amount": "25", "currency": "USD"})
    payment = client.post(
        TRANSFER, headers=h, json={"recipient_account_id": str(B), "amount": "1", "currency": "USD"}
    )
    assert loan.status_code == payment.status_code == 201
    yield client, headers, loan.json()["loan_id"], payment.json()["movement_id"]
    reset(engines[0])


@pytest.mark.parametrize("actor", ACTORS)
@pytest.mark.parametrize(("method", "path"), POLICY)
def test_matrix(cell, credentials, engines, actor, method, path):
    client, headers, lid, mid = cell
    expected = POLICY[method, path][ACTORS.index(actor)]
    target = path.format(account_id=A, loan_id=lid)
    h = dict(headers.get(actor, {}))
    name = "alice" if actor == "anonymous" else actor
    login = {"username": name, "password": credentials[name]}
    body = None
    if path == LOGIN:
        body = login
    elif path.endswith("/logout") and h:
        session = client.post(LOGIN, json=login)
        assert session.status_code == 200
        h = {"Authorization": "Bearer " + session.json()["access_token"]}
    elif path in (REQUEST, TRANSFER):
        h["Idempotency-Key"] = token_hex(16)
        body = {"amount": "2", "currency": "USD"}
        if path == TRANSFER:
            body["recipient_account_id"] = str(A if actor == "bob" else B)
    response = client.request(method, target, headers=h, json=body)
    assert response.status_code == expected
    data = response.json() if expected != 204 else None
    rid = response.headers["x-request-id"]
    if expected >= 400:
        code, message = {
            401: ("INVALID_AUTHENTICATION", "Invalid authentication."),
            403: ("FORBIDDEN", "Forbidden."),
            404: ("RESOURCE_NOT_FOUND", "Resource not found."),
        }[expected]
        assert data == {"error": {"code": code, "message": message, "request_id": rid}}
        assert all(
            v not in response.text
            for v in (lid, mid, str(A), "balance_cents", "amount_cents", "access_token")
        )
    elif path == LOGIN:
        assert data["token_type"] == "bearer" and data["expires_in"] == 900  # noqa: S105 - scheme
        assert data["account_id"] == {"alice": str(A), "bob": str(B), "admin": None}[name]
        token = {"Authorization": "Bearer " + data["access_token"]}
        probe = (
            "/api/v1/admin/loans" if name == "admin" else "/api/v1/accounts/" + data["account_id"]
        )
        assert client.get(probe, headers=token).status_code == 200
    elif expected == 204:
        assert not response.content and client.post(target, headers=h).status_code == 401
    elif path == "/health":
        assert data == {"status": "ok"}
    elif path.endswith("{account_id}"):
        assert data == {
            "account_id": str(A),
            "balance_cents": 9900,
            "currency": "USD",
            "status": "active",
        }
    elif path.endswith("/transactions"):
        (item,) = data["items"]
        assert item["movement_id"] == mid and item["delta_cents"] == -100
    elif path.endswith("{loan_id}"):
        assert (
            data["loan_id"] == lid and data["status"] == "pending" and data["amount_cents"] == 2500
        )
    elif path.endswith("/admin/loans"):
        (item,) = data["items"]
        assert item["loan_id"] == lid and item["account_id"] == str(A)
    elif path.endswith("/audit"):
        assert any(e["target_id"] == mid and e["action"] == "transfer" for e in data["items"])
        assert all(v not in response.text for v in ("password", "access_token", "Authorization"))
    elif path.endswith("/approve"):
        assert data["loan_id"] == lid and data["status"] == "approved"
    else:
        assert data["amount_cents"] == 200 and data["status"] == (
            "posted" if path == TRANSFER else "pending"
        )

    paid = path == TRANSFER and expected == 201
    created = path == REQUEST and expected == 201
    funded = path.endswith("/approve") and expected == 200
    delta = (200 if actor == "bob" else -200) if paid else 0
    assert reconcile(engines[2]) == []
    with engines[2].connect() as c:
        assert dict(c.execute(text("select id,balance_cents from accounts")).all()) == {
            A: 9900 + delta + 2500 * funded,
            B: 5100 - delta,
            T: 100000000 - 2500 * funded,
        }
        assert c.scalar(text("select count(*) from loans")) == 1 + created
        assert c.scalar(text("select count(*) from movements")) == 1 + paid + funded
        assert c.scalar(text("select count(*) from idempotency_records")) == 2 + paid + created
        assert c.scalar(text("select status from loans where id=:id"), {"id": lid}) == (
            "approved" if funded else "pending"
        )
        if paid or funded or created:
            uid = UUID(int=ACTORS.index(actor))
            resource = data["loan_id" if created else "movement_id"]
            if created:
                assert c.scalar(
                    text("select account_id from loans where id=:id"), {"id": resource}
                ) == (A if actor == "alice" else B)
            else:
                assert (
                    c.scalar(
                        text("select created_by from movements where id=:id"), {"id": resource}
                    )
                    == uid
                )
            assert (
                c.scalar(
                    text(
                        "select actor_user_id from audit_events where request_id=:rid and outcome='success'"
                    ),
                    {"rid": rid},
                )
                == uid
            )
