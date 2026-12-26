import re

from fastapi import Request
from fastapi.responses import JSONResponse

from sentinel.api.errors import error_response
from sentinel.domain.finance import FinancialError
from sentinel.domain.money import parse_cents


def intent_terms(request: Request, amount: str) -> tuple[str, int]:
    keys = request.headers.getlist("idempotency-key")
    if len(keys) != 1 or not re.fullmatch("[A-Za-z0-9_-]{16,128}", keys[0]):
        raise FinancialError("IDEMPOTENCY_KEY_REQUIRED")
    try:
        return keys[0], parse_cents(amount)
    except ValueError:
        raise FinancialError("INVALID_INPUT") from None


def handle_financial(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, FinancialError):
        return error_response(request, 500)
    if exc.code == "IDEMPOTENCY_KEY_REQUIRED":
        return error_response(request, 400, detail=(exc.code, "Supply one valid Idempotency-Key."))
    if exc.code in {
        "INSUFFICIENT_FUNDS",
        "ACCOUNT_UNAVAILABLE",
        "BALANCE_LIMIT_EXCEEDED",
        "INTENT_CONFLICT",
        "LOAN_NOT_PENDING",
    }:
        return error_response(request, 409, detail=(exc.code, "Operation cannot be completed."))
    if exc.code == "OUTCOME_UNKNOWN":
        return error_response(
            request,
            503,
            detail=(
                exc.code,
                "Check approval by loan ID or retry creation with the original Idempotency-Key and terms.",
            ),
        )
    return error_response(
        request,
        {"INVALID_INPUT": 422, "RESOURCE_NOT_FOUND": 404, "SERVICE_UNAVAILABLE": 503}.get(
            exc.code, 500
        ),
    )
