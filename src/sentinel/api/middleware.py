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
        if path in {"/api/v1/auth/login", "/api/v1/transfers"} and request.method == "POST":
            media = request.headers.getlist("content-type")
            if len(media) != 1 or media[0].split(";")[0].strip().lower() != "application/json":
                status = 415
        elif body and (path == "/api/v1/auth/logout" or path.startswith("/api/v1/accounts/")):
            status = 400
        if path == "/api/v1/transfers" or path.startswith(("/api/v1/auth/", "/api/v1/accounts/")):
            allowed = {"limit", "before_id"} if path.endswith("/transactions") else set()
            for key, value in request.query_params.multi_items():
                if (
                    key not in allowed
                    or len(request.query_params.getlist(key)) != 1
                    or not value.isascii()
                    or not value.isdigit()
                    or len(value) > 19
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
