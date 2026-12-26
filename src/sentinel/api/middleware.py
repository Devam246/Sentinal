import json
import logging
from collections.abc import Awaitable, Callable
from uuid import uuid4

from fastapi import Request, Response
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from sentinel.api.errors import error_response


async def correlate(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    request.state.request_id = str(uuid4())
    try:
        response = await call_next(request)
    except (OperationalError, PoolTimeout):
        response = error_response(request, 503)
    except Exception:
        response = error_response(request, 500)

    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    status = response.status_code
    logging.getLogger("sentinel").log(
        logging.ERROR if status >= 500 else logging.INFO,
        json.dumps(
            {
                "event": "http_response",
                "request_id": request.state.request_id,
                "route": getattr(request.scope.get("route"), "path", None),
                "status": status,
            }
        ),
    )
    return response


def unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate JSON member")
    return fields


def reject_constant(value: str) -> None:
    raise ValueError("Nonstandard JSON constant")


class InputBounds:
    """Count actual ASGI bytes before JSON parsing, including chunked bodies."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope, receive)
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 8192:
                await error_response(request, 413)(scope, receive, send)
                return
            body.extend(chunk)
        path = scope["path"]
        status = 0
        if (
            path in {"/api/v1/auth/login", "/api/v1/transfers", "/api/v1/loans"}
            and request.method == "POST"
        ):
            media = request.headers.getlist("content-type")
            if len(media) != 1 or media[0].split(";")[0].strip().lower() != "application/json":
                status = 415
            elif body:
                # Reject ambiguity before the framework collapses object pairs to a mapping.
                try:
                    json.loads(
                        body.decode("utf-8"),
                        object_pairs_hook=unique_fields,
                        parse_constant=reject_constant,
                    )
                except (ValueError, RecursionError):
                    status = 400
        elif body and (
            path == "/api/v1/auth/logout"
            or path.startswith(("/api/v1/accounts/", "/api/v1/admin/", "/api/v1/loans/"))
        ):
            status = 400
        if path.startswith("/api/v1/"):
            queue = path == "/api/v1/admin/loans"
            allowed = set()
            if queue:
                allowed = {"limit", "before_id", "status", "loan_id"}
            elif path == "/api/v1/admin/audit" or path.endswith("/transactions"):
                allowed = {"limit", "before_id"}
            for key, value in request.query_params.multi_items():
                numeric = key == "limit" or (key == "before_id" and not queue)
                if (
                    key not in allowed
                    or len(request.query_params.getlist(key)) != 1
                    or (numeric and (not value.isascii() or not value.isdigit() or len(value) > 19))
                ):
                    status = 422
                    break
        if status:
            await error_response(request, status)(scope, receive, send)
            return

        delivered = False

        async def replay() -> Message:
            nonlocal delivered
            if delivered:
                return await receive()
            delivered = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, send)
