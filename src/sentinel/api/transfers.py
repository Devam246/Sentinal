import re
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import Engine

from sentinel.api.errors import error_response
from sentinel.api.identity import Strict, principal_dependency
from sentinel.application.transfers import TransferError, execute
from sentinel.domain.access import Principal
from sentinel.domain.money import parse_cents


class TransferInput(Strict):
    recipient_account_id: str
    amount: str
    currency: Literal["USD"]


class Posted(Strict):
    movement_id: UUID
    amount_cents: int
    currency: Literal["USD"] = "USD"
    status: Literal["posted"] = "posted"


def handle_transfer(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, TransferError):
        return error_response(request, 500)
    if exc.code == "IDEMPOTENCY_KEY_REQUIRED":
        return error_response(request, 400, detail=(exc.code, "Supply one valid Idempotency-Key."))
    if exc.code in {
        "INSUFFICIENT_FUNDS",
        "ACCOUNT_UNAVAILABLE",
        "BALANCE_LIMIT_EXCEEDED",
        "INTENT_CONFLICT",
    }:
        return error_response(request, 409, detail=(exc.code, "Transfer cannot be completed."))
    if exc.code == "OUTCOME_UNKNOWN":
        return error_response(
            request, 503, detail=(exc.code, "Retry with the original Idempotency-Key and terms.")
        )
    return error_response(
        request,
        {"INVALID_INPUT": 422, "RESOURCE_NOT_FOUND": 404, "SERVICE_UNAVAILABLE": 503}.get(
            exc.code, 500
        ),
    )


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
        keys = request.headers.getlist("idempotency-key")
        if len(keys) != 1 or not re.fullmatch("[A-Za-z0-9_-]{16,128}", keys[0]):
            raise TransferError("IDEMPOTENCY_KEY_REQUIRED")
        try:
            recipient = UUID(command.recipient_account_id)
            if str(recipient) != command.recipient_account_id.lower():
                raise ValueError
            cents = parse_cents(command.amount)
        except ValueError:
            raise TransferError("INVALID_INPUT") from None
        receipt = execute(
            engine, principal, recipient, cents, keys[0], UUID(request.state.request_id)
        )
        if receipt.replayed:
            response.headers["Idempotency-Replayed"] = "true"
        return Posted(movement_id=receipt.movement_id, amount_cents=receipt.amount_cents)

    return router
