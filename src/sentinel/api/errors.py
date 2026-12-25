import json
import logging
from uuid import UUID

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from sentinel.application.access import audit
from sentinel.domain.access import Concealed, Denial, Forbidden, Limited, Unauthenticated
from sentinel.persistence.database import unit_of_work

ERRORS = {
    400: ("MALFORMED_REQUEST", "Malformed request."),
    401: ("INVALID_AUTHENTICATION", "Invalid authentication."),
    403: ("FORBIDDEN", "Forbidden."),
    413: ("REQUEST_TOO_LARGE", "Request too large."),
    415: ("UNSUPPORTED_MEDIA_TYPE", "Expected JSON."),
    429: ("RATE_LIMITED", "Too many attempts."),
    404: ("RESOURCE_NOT_FOUND", "Resource not found."),
    405: ("METHOD_NOT_ALLOWED", "Method not allowed."),
    422: ("INVALID_INPUT", "Invalid request."),
    500: ("INTERNAL_ERROR", "Internal server error."),
    503: ("SERVICE_UNAVAILABLE", "Service temporarily unavailable."),
}


def error_response(
    request: Request, status: int, *, detail: tuple[str, str] | None = None
) -> JSONResponse:
    if detail is None and status not in ERRORS:
        status = 500
    code, message = detail if detail is not None else ERRORS[status]
    return JSONResponse(
        {"error": {"code": code, "message": message, "request_id": request.state.request_id}},
        status_code=status,
    )


async def handle_http(request: Request, exc: Exception) -> JSONResponse:
    if isinstance(exc, RequestValidationError):
        return error_response(
            request, 400 if any(e["type"] == "json_invalid" for e in exc.errors()) else 422
        )
    if isinstance(exc, HTTPException):
        response = error_response(request, exc.status_code)
        if exc.status_code == 405 and exc.headers and "Allow" in exc.headers:
            response.headers["Allow"] = exc.headers["Allow"]
        return response
    return error_response(request, 500)


def handle_denial(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, Denial):
        return error_response(request, 500)
    status = {Unauthenticated: 401, Forbidden: 403, Concealed: 404, Limited: 429}[type(exc)]
    action = {"/api/v1/auth/login": "login", "/api/v1/auth/logout": "logout"}.get(
        request.url.path, "authorization"
    )
    try:
        with unit_of_work(request.app.state.engine) as session:
            audit(session, UUID(request.state.request_id), exc.actor, action, ERRORS[status][0])
    except Exception:
        logging.getLogger("sentinel").error(
            json.dumps({"event": "denial_audit_failed", "request_id": request.state.request_id})
        )
    response = error_response(request, status)
    if status == 401 and action != "login":
        response.headers["WWW-Authenticate"] = "Bearer"
    if isinstance(exc, Limited):
        response.headers["Retry-After"] = str(exc.delay)
    return response
