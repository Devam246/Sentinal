from hashlib import sha256
from uuid import UUID

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from sentinel.application.financial import Intent, Receipt, complete, post, reserve, run, success
from sentinel.domain.access import Principal, require_customer
from sentinel.domain.finance import require_amount


def execute(
    engine: Engine, principal: Principal, recipient: UUID, cents: int, key: str, request_id: UUID
) -> Receipt:
    require_customer(principal)
    require_amount(cents)
    actor = principal.user_id
    fingerprint = sha256(f"transfer:v1:{recipient}:USD:{cents}".encode("ascii")).hexdigest()
    intent = Intent(actor, "transfer", key, fingerprint)

    def transfer(session: Session) -> Receipt:
        prior = reserve(session, intent)
        if prior:
            return prior
        mid = post(session, actor, recipient, cents)
        complete(session, intent, mid)
        success(session, actor, request_id, "transfer", mid)
        return Receipt(mid, cents)

    return run(engine, transfer, intent)
