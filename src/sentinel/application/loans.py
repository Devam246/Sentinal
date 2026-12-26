"""Customer requests and the administrator's one-way funding transition."""

from hashlib import sha256
from uuid import UUID

from sqlalchemy import Engine, func, insert, select, tuple_, update
from sqlalchemy.orm import Session

from sentinel.application.financial import Intent, Receipt, complete, post, reserve, run, success
from sentinel.domain.access import Concealed, Principal, require_admin, require_customer
from sentinel.domain.finance import FinancialError, require_amount, require_pending
from sentinel.persistence.models import accounts, audit_events, loans, movements


def submit(engine: Engine, principal: Principal, cents: int, key: str, request_id: UUID) -> Receipt:
    require_customer(principal)
    require_amount(cents)
    actor = principal.user_id
    fingerprint = sha256(f"loan_request:v1:USD:{cents}".encode("ascii")).hexdigest()
    intent = Intent(actor, "loan_request", key, fingerprint)

    def create(session: Session) -> Receipt:
        prior = reserve(session, intent)
        if prior:
            return prior
        account = session.execute(
            select(accounts.c.id, accounts.c.status)
            .where(accounts.c.owner_user_id == actor, accounts.c.kind == "customer")
            .with_for_update()
        ).one_or_none()
        if account is None or account.status != "active":
            raise FinancialError("ACCOUNT_UNAVAILABLE")
        lid = session.execute(
            insert(loans).values(account_id=account.id, requested_cents=cents).returning(loans.c.id)
        ).scalar_one()
        complete(session, intent, lid)
        success(session, actor, request_id, "loan_request", lid)
        return Receipt(lid, cents)

    return run(engine, create, intent)


def approve(engine: Engine, principal: Principal, loan_id: UUID, request_id: UUID) -> Receipt:
    require_admin(principal)
    actor = principal.user_id

    def fund(session: Session) -> Receipt:
        loan = session.execute(
            select(loans.c.status, loans.c.account_id, loans.c.requested_cents)
            .where(loans.c.id == loan_id)
            .with_for_update()
        ).one_or_none()
        if loan is None:
            raise FinancialError("RESOURCE_NOT_FOUND")
        require_pending(loan.status)
        mid = post(session, actor, loan.account_id, loan.requested_cents, loan_id=loan_id)
        session.execute(
            update(loans)
            .where(loans.c.id == loan_id, loans.c.status == "pending")
            .values(status="approved", approved_by=actor, approved_at=func.clock_timestamp())
            .returning(loans.c.id)
        ).scalar_one()
        success(session, actor, request_id, "loan_approval", loan_id)
        return Receipt(mid, loan.requested_cents)

    return run(engine, fund)


DETAIL = (
    loans.c.id.label("loan_id"),
    loans.c.requested_cents.label("amount_cents"),
    loans.c.currency,
    loans.c.status,
    loans.c.requested_at,
    loans.c.approved_at,
)


def retrieve(engine: Engine, principal: Principal, loan_id: UUID) -> dict[str, object]:
    require_customer(principal)
    with engine.connect() as conn:
        row = (
            conn.execute(
                select(*DETAIL)
                .join(accounts, accounts.c.id == loans.c.account_id)
                .where(
                    loans.c.id == loan_id,
                    accounts.c.owner_user_id == principal.user_id,
                    accounts.c.kind == "customer",
                )
            )
            .mappings()
            .one_or_none()
        )
    if row is None:
        raise Concealed(principal.user_id)
    return dict(row)


def queue(
    engine: Engine,
    principal: Principal,
    status: str | None,
    loan_id: UUID | None,
    limit: int,
    before_id: UUID | None,
) -> dict[str, object]:
    require_admin(principal)
    query = select(*DETAIL, loans.c.account_id, movements.c.id.label("movement_id")).outerjoin(
        movements, movements.c.loan_id == loans.c.id
    )
    if loan_id:
        query = query.where(loans.c.id == loan_id)
    if status or not loan_id:
        query = query.where(loans.c.status == (status or "pending"))
    with engine.connect() as conn:
        if before_id:
            # The cursor loan may have left the pending queue since the previous page.
            at = conn.scalar(select(loans.c.requested_at).where(loans.c.id == before_id))
            if at is None:
                raise FinancialError("INVALID_INPUT")
            query = query.where(tuple_(loans.c.requested_at, loans.c.id) < (at, before_id))
        rows = (
            conn.execute(
                query.order_by(loans.c.requested_at.desc(), loans.c.id.desc()).limit(limit + 1)
            )
            .mappings()
            .all()
        )
    return {
        "items": [dict(r) for r in rows[:limit]],
        "next_before_id": rows[limit - 1]["loan_id"] if len(rows) > limit else None,
    }


def audit_page(
    engine: Engine, principal: Principal, limit: int, before_id: int | None
) -> dict[str, object]:
    require_admin(principal)
    c = audit_events.c
    query = select(
        c.id,
        c.request_id,
        c.actor_user_id,
        c.action,
        c.outcome,
        c.target_type,
        c.target_id,
        c.reason_code,
        c.created_at,
    )
    if before_id:
        query = query.where(c.id < before_id)
    with engine.connect() as conn:
        rows = conn.execute(query.order_by(c.id.desc()).limit(limit + 1)).mappings().all()
    return {
        "items": [dict(r) for r in rows[:limit]],
        "next_before_id": rows[limit - 1]["id"] if len(rows) > limit else None,
    }
