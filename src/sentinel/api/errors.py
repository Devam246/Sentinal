from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

ERRORS = {
    404: ("RESOURCE_NOT_FOUND", "Resource not found."),
    405: ("METHOD_NOT_ALLOWED", "Method not allowed."),
    422: ("INVALID_INPUT", "Invalid request."),
    500: ("INTERNAL_ERROR", "Internal server error."),
    503: ("SERVICE_UNAVAILABLE", "Service temporarily unavailable."),
}


def error_response(request: Request, status: int) -> JSONResponse:
    if status not in ERRORS:
        status = 500
    code, message = ERRORS[status]
    return JSONResponse(
        {"error": {"code": code, "message": message, "request_id": request.state.request_id}},
        status_code=status,
    )


async def handle_http(request: Request, exc: Exception) -> JSONResponse:
    if isinstance(exc, RequestValidationError):
        return error_response(request, 422)
    if isinstance(exc, HTTPException):
        response = error_response(request, exc.status_code)
        if exc.status_code == 405 and exc.headers and "Allow" in exc.headers:
            response.headers["Allow"] = exc.headers["Allow"]
        return response
    return error_response(request, 500)
