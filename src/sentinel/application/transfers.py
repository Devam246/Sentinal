"""One PostgreSQL transaction per attempt, including intent and success audit."""

from dataclasses import dataclass
from hashlib import sha256
from secrets import randbelow
from time import sleep
from uuid import UUID, uuid4

from sqlalchemy import Engine, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.orm import Session

from sentinel.domain.access import Principal, require_customer
from sentinel.domain.money import MAX_BALANCE, MAX_CENTS
from sentinel.persistence.database import unit_of_work
from sentinel.persistence.models import accounts, audit_events, journal_entries, movements, users
from sentinel.persistence.models import idempotency_records as intents


class TransferError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class Transfer:
    actor: UUID
    recipient: UUID
    cents: int
    key: str
    request_id: UUID

    @property
    def fingerprint(self) -> str:
        return sha256(f"transfer:v1:{self.recipient}:USD:{self.cents}".encode("ascii")).hexdigest()


@dataclass(frozen=True)
class Receipt:
    movement_id: UUID
    amount_cents: int
    replayed: bool


def existing(session: Session, cmd: Transfer) -> Receipt | None:
    # A second statement sees the winner even if its commit happened while INSERT waited.
    row = session.execute(
        select(intents.c.request_hash, movements.c.id, movements.c.amount_cents)
        .join(movements, intents.c.movement_id == movements.c.id)
        .where(
            intents.c.actor_user_id == cmd.actor,
            intents.c.operation == "transfer",
            intents.c.key == cmd.key,
            intents.c.http_status == 201,
            movements.c.created_by == cmd.actor,
            movements.c.kind == "transfer",
        )
    ).one_or_none()
    if row is None:
        return None
    if row.request_hash != cmd.fingerprint:
        raise TransferError("INTENT_CONFLICT")
    return Receipt(row.id, row.amount_cents, True)


def reserve(session: Session, cmd: Transfer) -> Receipt | None:
    stmt = (
        pg_insert(intents)
        .values(
            actor_user_id=cmd.actor, operation="transfer", key=cmd.key, request_hash=cmd.fingerprint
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


def lock_pair(session: Session, cmd: Transfer) -> UUID:
    # Ownership and account IDs are immutable to the runtime role.
    source: UUID = session.execute(
        select(accounts.c.id).where(
            accounts.c.owner_user_id == cmd.actor, accounts.c.kind == "customer"
        )
    ).scalar_one()
    if source == cmd.recipient:
        raise TransferError("INVALID_INPUT")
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
            .where(accounts.c.id.in_([source, cmd.recipient]))
            .order_by(accounts.c.id)
            .with_for_update()
        )
    }
    sender = locked[source]
    target = locked.get(cmd.recipient)
    if target is None or target.kind != "customer" or target.status != "active":
        raise TransferError("RESOURCE_NOT_FOUND")
    eligible = set(
        session.scalars(
            select(users.c.id).where(
                users.c.id.in_([cmd.actor, target.owner_user_id]),
                users.c.active,
                users.c.role == "customer",
            )
        )
    )
    if target.owner_user_id not in eligible:
        raise TransferError("RESOURCE_NOT_FOUND")
    if sender.owner_user_id != cmd.actor or sender.status != "active" or cmd.actor not in eligible:
        raise TransferError("ACCOUNT_UNAVAILABLE")
    if sender.balance_cents < cmd.cents:
        raise TransferError("INSUFFICIENT_FUNDS")
    if target.balance_cents > MAX_BALANCE - cmd.cents:
        raise TransferError("BALANCE_LIMIT_EXCEEDED")
    return source


def post(session: Session, cmd: Transfer) -> Receipt:
    prior = reserve(session, cmd)
    if prior is not None:
        return prior
    source = lock_pair(session, cmd)
    balance = accounts.c.balance_cents
    session.execute(
        update(accounts)
        .where(accounts.c.id == source, balance >= cmd.cents)
        .values(balance_cents=balance - cmd.cents)
        .returning(accounts.c.id)
    ).scalar_one()
    session.execute(
        update(accounts)
        .where(accounts.c.id == cmd.recipient, balance <= MAX_BALANCE - cmd.cents)
        .values(balance_cents=balance + cmd.cents)
        .returning(accounts.c.id)
    ).scalar_one()
    mid = uuid4()
    session.execute(
        insert(movements).values(
            id=mid,
            kind="transfer",
            source_account_id=source,
            destination_account_id=cmd.recipient,
            amount_cents=cmd.cents,
            created_by=cmd.actor,
        )
    )
    session.execute(
        insert(journal_entries),
        [
            {"movement_id": mid, "account_id": source, "delta_cents": -cmd.cents},
            {"movement_id": mid, "account_id": cmd.recipient, "delta_cents": cmd.cents},
        ],
    )
    session.execute(
        update(intents)
        .where(
            intents.c.actor_user_id == cmd.actor,
            intents.c.operation == "transfer",
            intents.c.key == cmd.key,
            intents.c.http_status.is_(None),
        )
        .values(movement_id=mid, http_status=201)
        .returning(intents.c.movement_id)
    ).scalar_one()
    session.execute(
        insert(audit_events).values(
            request_id=cmd.request_id,
            actor_user_id=cmd.actor,
            action="transfer",
            outcome="success",
            target_type="movement",
            target_id=mid,
        )
    )
    return Receipt(mid, cmd.cents, False)


def resolve_uncertain(engine: Engine, cmd: Transfer) -> Receipt:
    # Never issue a second payment when COMMIT may already have succeeded.
    try:
        with unit_of_work(engine) as session:
            receipt = existing(session, cmd)
        if receipt is not None:
            return receipt
    except SQLAlchemyError:
        pass
    raise TransferError("OUTCOME_UNKNOWN")


def execute(
    engine: Engine, principal: Principal, recipient: UUID, cents: int, key: str, request_id: UUID
) -> Receipt:
    require_customer(principal)
    if type(cents) is not int or not 1 <= cents <= MAX_CENTS:
        raise TransferError("INVALID_INPUT")
    cmd = Transfer(principal.user_id, recipient, cents, key, request_id)
    for attempt in range(2):
        committing = False
        try:
            with unit_of_work(engine) as session:
                result = post(session, cmd)
                committing = True
            return result
        except DBAPIError as exc:
            state = getattr(exc.orig, "sqlstate", None)
            if state in {"40P01", "40001", "55P03"}:
                if attempt == 0:
                    sleep((10 + randbelow(41)) / 1000)
                    continue
                raise TransferError("SERVICE_UNAVAILABLE") from None
            if committing and (
                exc.connection_invalidated
                or not state
                or state.startswith("08")
                or state in {"40003", "57P01", "57P02"}
            ):
                return resolve_uncertain(engine, cmd)
            raise
    raise RuntimeError("Unexpected retry state")
