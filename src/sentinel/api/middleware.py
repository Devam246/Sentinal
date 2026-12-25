import json
import logging
from collections.abc import Awaitable, Callable
from uuid import uuid4

from fastapi import Request, Response

from sentinel.api.errors import error_response


async def correlate(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    request.state.request_id = str(uuid4())
    try:
        response = await call_next(request)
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
