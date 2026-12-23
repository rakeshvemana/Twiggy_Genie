"""Request context middleware (pure ASGI).

Implemented as raw ASGI instead of `BaseHTTPMiddleware` on purpose: the latter buffers
and re-wraps responses in ways that interfere with Server-Sent Events and the MCP Streamable
HTTP transport planned for later phases. This version streams everything through untouched.

Responsibilities:
  * assign / propagate a request id (header `X-Request-ID`, validated) and expose it to logs;
  * log one line per request: method, path, status, duration. Headers and bodies are never
    logged, so `Authorization` values cannot leak;
  * turn unexpected exceptions into the structured 500 response *inside* the CORS layer, so
    browsers see the real error instead of an opaque CORS failure.
"""

from __future__ import annotations

import logging
import re
import time
import uuid

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.exceptions import ErrorBody, ErrorResponse, error_response
from app.core.logging import request_id_var

logger = logging.getLogger("app.request")

REQUEST_ID_HEADER = b"x-request-id"
_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
MAX_BODY_BYTES = 64 * 1024  # the longest valid request, a chat message, is far smaller
_QUIET_PATHS = frozenset({"/health"})  # logged at DEBUG: orchestrators poll these constantly


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = dict(scope["headers"]).get(REQUEST_ID_HEADER, b"").decode("latin-1")
        request_id = incoming if _SAFE_REQUEST_ID.match(incoming) else uuid.uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status_code = 500
        response_started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status_code = message["status"]
                headers = list(message.get("headers", []))
                headers.append((REQUEST_ID_HEADER, request_id.encode("latin-1")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception as exc:
            logger.error("unhandled exception", exc_info=exc)
            if response_started:
                raise  # too late to change the response; let the server close the connection
            status_code = 500
            body = ErrorResponse(
                error=ErrorBody(
                    code="internal_error", message="Internal server error", request_id=request_id
                )
            ).model_dump_json(exclude_none=True)
            await send_wrapper(
                {
                    "type": "http.response.start",
                    "status": 500,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode()),
                    ],
                }
            )
            await send_wrapper({"type": "http.response.body", "body": body.encode()})
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            level = logging.DEBUG if scope["path"] in _QUIET_PATHS else logging.INFO
            logger.log(
                level,
                "request",
                extra={
                    "method": scope["method"],
                    "path": scope["path"],
                    "status": status_code,
                    "duration_ms": duration_ms,
                },
            )
            request_id_var.reset(token)


class BodyLimitMiddleware:
    """Refuses oversized requests before they are held in memory or parsed.

    Reads the whole body first, so it also covers bodies sent without a Content-Length.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        body, more = b"", True
        while more:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body += message.get("body", b"")
            more = message.get("more_body", False)
            if len(body) > MAX_BODY_BYTES:
                refused = error_response(413, "too_large", "The request is too large")
                refused.headers["Connection"] = "close"  # the rest of the body is not read
                await refused(scope, receive, send)
                return
        replayed = False

        async def replay() -> Message:
            nonlocal replayed
            if replayed:
                return await receive()
            replayed = True
            return {"type": "http.request", "body": body, "more_body": False}

        await self.app(scope, replay, send)
