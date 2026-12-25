from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import Engine, func, insert, select, update
from sqlalchemy.orm import Session

from sentinel.domain.access import Concealed, Principal, Unauthenticated, require_customer
from sentinel.persistence.database import unit_of_work
from sentinel.persistence.models import accounts, audit_events, movements, sessions, users
from sentinel.persistence.models import journal_entries as entries
from sentinel.security import passwords, quota, tokens


def audit(
    session: Session, request_id: UUID, actor: UUID | None, action: str, reason: str | None = None
) -> None:
    session.execute(
        insert(audit_events).values(
            request_id=request_id,
            actor_user_id=actor,
            action=action,
            outcome="denied" if reason else "success",
            reason_code=reason,
        )
    )


def login(
    engine: Engine,
    signing: bytes,
    limiter: bytes,
    request_id: UUID,
    client: str,
    name: str,
    password: str,
) -> tuple[str, UUID | None]:
    name = name.lower()
    quota.consume(engine, limiter, client, name)
    with engine.connect() as conn:
        row = conn.execute(
            select(users.c.id, users.c.password_hash, users.c.active).where(
                users.c.username_normalized == name
            )
        ).one_or_none()
    valid = passwords.matches(row.password_hash if row else None, password)
    if not valid or row is None or not row.active:
        raise Unauthenticated(row.id if row else None)

    with unit_of_work(engine) as session:
        role = session.scalar(
            select(users.c.role).where(
                users.c.id == row.id, users.c.active, users.c.password_hash == row.password_hash
            )
        )
        if role is None:
            raise Unauthenticated(row.id)
        account_id = None
        if role == "customer":
            account_id = session.execute(
                select(accounts.c.id).where(
                    accounts.c.owner_user_id == row.id, accounts.c.kind == "customer"
                )
            ).scalar_one()
        sid = uuid4()
        issued = datetime.now(UTC).replace(microsecond=0)
        session.execute(
            insert(sessions).values(
                id=sid,
                user_id=row.id,
                issued_at=issued,
                expires_at=issued + timedelta(seconds=tokens.LIFETIME),
            )
        )
        audit(session, request_id, row.id, "login")
        token = tokens.issue(signing, row.id, sid, int(issued.timestamp()))
    return token, account_id


def authenticate(engine: Engine, key: bytes, token: str) -> Principal:
    actor, sid = tokens.verify(key, token)
    with engine.connect() as conn:
        role = conn.scalar(
            select(users.c.role)
            .select_from(users.join(sessions))
            .where(
                users.c.id == actor,
                users.c.active,
                sessions.c.id == sid,
                sessions.c.revoked_at.is_(None),
                sessions.c.issued_at <= func.clock_timestamp(),
                sessions.c.expires_at > func.clock_timestamp(),
            )
        )
    if role is None:
        raise Unauthenticated()
    return Principal(actor, sid, role)


def logout(engine: Engine, principal: Principal, request_id: UUID) -> None:
    with unit_of_work(engine) as session:
        changed = session.scalar(
            update(sessions)
            .where(
                sessions.c.id == principal.session_id,
                sessions.c.user_id == principal.user_id,
                sessions.c.revoked_at.is_(None),
            )
            .values(revoked_at=func.clock_timestamp())
            .returning(sessions.c.id)
        )
        if changed is None:
            raise Unauthenticated(principal.user_id)
        audit(session, request_id, principal.user_id, "logout")


def owned_account(engine: Engine, principal: Principal, account_id: UUID) -> dict[str, object]:
    require_customer(principal)
    with engine.connect() as conn:
        row = (
            conn.execute(
                select(
                    accounts.c.id.label("account_id"),
                    accounts.c.balance_cents,
                    accounts.c.currency,
                    accounts.c.status,
                ).where(
                    accounts.c.id == account_id,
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


def history(
    engine: Engine, principal: Principal, account_id: UUID, limit: int, before: int | None
) -> dict[str, object]:
    owned_account(engine, principal, account_id)
    query = (
        select(
            entries.c.id.label("entry_id"),
            entries.c.movement_id,
            movements.c.kind,
            entries.c.delta_cents,
            movements.c.currency,
            entries.c.created_at,
        )
        .select_from(entries.join(movements).join(accounts, entries.c.account_id == accounts.c.id))
        .where(
            entries.c.account_id == account_id,
            accounts.c.owner_user_id == principal.user_id,
            accounts.c.kind == "customer",
        )
    )
    if before is not None:
        query = query.where(entries.c.id < before)
    with engine.connect() as conn:
        rows = conn.execute(query.order_by(entries.c.id.desc()).limit(limit + 1)).mappings().all()
    return {
        "items": [dict(row) for row in rows[:limit]],
        "next_before_id": rows[limit - 1]["entry_id"] if len(rows) > limit else None,
    }
