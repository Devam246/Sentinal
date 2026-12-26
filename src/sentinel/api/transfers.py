from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import Engine

from sentinel.api.financial import intent_terms
from sentinel.api.identity import Strict, principal_dependency
from sentinel.application.transfers import execute
from sentinel.domain.access import Principal
from sentinel.domain.finance import FinancialError


class TransferInput(Strict):
    recipient_account_id: str
    amount: str
    currency: Literal["USD"]


class Posted(Strict):
    movement_id: UUID
    amount_cents: int
    currency: Literal["USD"] = "USD"
    status: Literal["posted"] = "posted"


def transfer_router(engine: Engine, signing: bytes) -> APIRouter:
    router = APIRouter(prefix="/api/v1")
    authenticated = Depends(principal_dependency(engine, signing))

    @router.post("/transfers", status_code=201)
    def transfer(
        command: TransferInput,
        request: Request,
        response: Response,
        principal: Principal = authenticated,
    ) -> Posted:
        key, cents = intent_terms(request, command.amount)
        try:
            recipient = UUID(command.recipient_account_id)
            if str(recipient) != command.recipient_account_id.lower():
                raise ValueError
        except ValueError:
            raise FinancialError("INVALID_INPUT") from None
        receipt = execute(engine, principal, recipient, cents, key, UUID(request.state.request_id))
        if receipt.replayed:
            response.headers["Idempotency-Replayed"] = "true"
        return Posted(movement_id=receipt.resource_id, amount_cents=receipt.amount_cents)

    return router
