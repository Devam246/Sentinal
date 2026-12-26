"""One PostgreSQL transaction per attempt, including intent and success audit."""

from collections.abc import Callable
from dataclasses import dataclass
from secrets import randbelow
from time import sleep
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import Engine, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.orm import Session

from sentinel.domain.finance import FinancialError
from sentinel.domain.money import MAX_BALANCE
from sentinel.persistence.database import unit_of_work
from sentinel.persistence.models import (
    accounts,
    audit_events,
    journal_entries,
    loans,
    movements,
    users,
)
from sentinel.persistence.models import idempotency_records as intents


@dataclass(frozen=True)
class Intent:
    actor: UUID
    operation: Literal["transfer", "loan_request"]
    key: str
    fingerprint: str


@dataclass(frozen=True)
class Receipt:
    resource_id: UUID
    amount_cents: int
    replayed: bool = False


def existing(session: Session, cmd: Intent) -> Receipt | None:
    # A fresh statement sees the winner even if INSERT waited on its commit.
    if cmd.operation == "transfer":
        query = (
            select(intents.c.request_hash, movements.c.id, movements.c.amount_cents)
            .join(movements, intents.c.movement_id == movements.c.id)
            .where(movements.c.created_by == cmd.actor, movements.c.kind == "transfer")
        )
    else:
        query = (
            select(
                intents.c.request_hash, loans.c.id, loans.c.requested_cents.label("amount_cents")
            )
            .join(loans, intents.c.loan_id == loans.c.id)
            .join(accounts, accounts.c.id == loans.c.account_id)
            .where(accounts.c.owner_user_id == cmd.actor)
        )
    row = session.execute(
        query.where(
            intents.c.actor_user_id == cmd.actor,
            intents.c.operation == cmd.operation,
            intents.c.key == cmd.key,
            intents.c.http_status == 201,
        )
    ).one_or_none()
    if row is None:
        return None
    if row.request_hash != cmd.fingerprint:
        raise FinancialError("INTENT_CONFLICT")
    return Receipt(row.id, row.amount_cents, True)


def reserve(session: Session, cmd: Intent) -> Receipt | None:
    stmt = (
        pg_insert(intents)
        .values(
            actor_user_id=cmd.actor,
            operation=cmd.operation,
            key=cmd.key,
            request_hash=cmd.fingerprint,
        )
        .on_conflict_do_nothing(index_elements=["actor_user_id", "operation", "key"])
        .returning(intents.c.actor_user_id)
    )
    if session.scalar(stmt) is not None:
        return None
    receipt = existing(session, cmd)
    if receipt is None:
        raise RuntimeError("Committed intent missing its result")
    return receipt


def complete(session: Session, cmd: Intent, resource_id: UUID) -> None:
    column = intents.c.movement_id if cmd.operation == "transfer" else intents.c.loan_id
    session.execute(
        update(intents)
        .where(
            intents.c.actor_user_id == cmd.actor,
            intents.c.operation == cmd.operation,
            intents.c.key == cmd.key,
            intents.c.http_status.is_(None),
        )
        .values({column: resource_id, intents.c.http_status: 201})
        .returning(column)
    ).scalar_one()


def success(
    session: Session,
    actor: UUID,
    request_id: UUID,
    action: Literal["transfer", "loan_request", "loan_approval"],
    target_id: UUID,
) -> None:
    session.execute(
        insert(audit_events).values(
            request_id=request_id,
            actor_user_id=actor,
            action=action,
            outcome="success",
            target_type="movement" if action == "transfer" else "loan",
            target_id=target_id,
        )
    )


def post(
    session: Session, actor: UUID, recipient: UUID, cents: int, *, loan_id: UUID | None = None
) -> UUID:
    # Ownership and account IDs are immutable to the runtime role.
    source_filter = (
        accounts.c.kind == "treasury"
        if loan_id
        else ((accounts.c.owner_user_id == actor) & (accounts.c.kind == "customer"))
    )
    source: UUID = session.execute(select(accounts.c.id).where(source_filter)).scalar_one()
    if source == recipient:
        raise FinancialError("INVALID_INPUT")
    locked = {
        row.id: row
        for row in session.execute(
            select(
                accounts.c.id,
                accounts.c.owner_user_id,
                accounts.c.status,
                accounts.c.kind,
                accounts.c.balance_cents,
            )
            .where(accounts.c.id.in_([source, recipient]))
            .order_by(accounts.c.id)
            .with_for_update()
        )
    }
    sender = locked[source]
    target = locked.get(recipient)
    if target is None or target.kind != "customer" or target.status != "active":
        raise FinancialError("ACCOUNT_UNAVAILABLE" if loan_id else "RESOURCE_NOT_FOUND")
    eligible = set(
        session.scalars(
            select(users.c.id).where(
                users.c.id.in_([actor, target.owner_user_id]),
                users.c.active,
                users.c.role == "customer",
            )
        )
    )
    if target.owner_user_id not in eligible:
        raise FinancialError("ACCOUNT_UNAVAILABLE" if loan_id else "RESOURCE_NOT_FOUND")

    if sender.status != "active" or (
        loan_id is None and (sender.owner_user_id != actor or actor not in eligible)
    ):
        raise FinancialError("ACCOUNT_UNAVAILABLE")
    if sender.balance_cents < cents:
        raise FinancialError("INSUFFICIENT_FUNDS")
    if target.balance_cents > MAX_BALANCE - cents:
        raise FinancialError("BALANCE_LIMIT_EXCEEDED")
    balance = accounts.c.balance_cents
    session.execute(
        update(accounts)
        .where(accounts.c.id == source, balance >= cents)
        .values(balance_cents=balance - cents)
        .returning(accounts.c.id)
    ).scalar_one()
    session.execute(
        update(accounts)
        .where(accounts.c.id == recipient, balance <= MAX_BALANCE - cents)
        .values(balance_cents=balance + cents)
        .returning(accounts.c.id)
    ).scalar_one()
    mid = uuid4()
    session.execute(
        insert(movements).values(
            id=mid,
            kind="loan_disbursement" if loan_id else "transfer",
            loan_id=loan_id,
            source_account_id=source,
            destination_account_id=recipient,
            amount_cents=cents,
            created_by=actor,
        )
    )
    session.execute(
        insert(journal_entries),
        [
            {"movement_id": mid, "account_id": source, "delta_cents": -cents},
            {"movement_id": mid, "account_id": recipient, "delta_cents": cents},
        ],
    )
    return mid


def resolve_uncertain(engine: Engine, cmd: Intent) -> Receipt:
    # Never issue a second payment when COMMIT may already have succeeded.
    try:
        with unit_of_work(engine) as session:
            receipt = existing(session, cmd)
        if receipt is not None:
            return receipt
    except SQLAlchemyError:
        pass
    raise FinancialError("OUTCOME_UNKNOWN")


def run(
    engine: Engine, work: Callable[[Session], Receipt], intent: Intent | None = None
) -> Receipt:
    for attempt in range(2):
        committing = False
        try:
            with unit_of_work(engine) as session:
                result = work(session)
                committing = True
            return result
        except DBAPIError as exc:
            state = getattr(exc.orig, "sqlstate", None)
            if state in {"40P01", "40001", "55P03"}:
                if attempt == 0:
                    sleep((10 + randbelow(41)) / 1000)
                    continue
                raise FinancialError("SERVICE_UNAVAILABLE") from None
            if committing and (
                exc.connection_invalidated
                or not state
                or state.startswith("08")
                or state in {"40003", "57P01", "57P02"}
            ):
                if intent is None:
                    raise FinancialError("OUTCOME_UNKNOWN") from None
                return resolve_uncertain(engine, intent)
            raise
    raise RuntimeError("Unexpected retry state")
