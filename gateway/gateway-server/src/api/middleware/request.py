# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Request middleware for API standardization.

Provides middleware for request ID generation/propagation and
other cross-cutting concerns.

Both classes are pure ASGI middleware rather than Starlette's
``BaseHTTPMiddleware``. That base class runs the rest of the stack in a new
task behind a memory stream for every request and wraps the response to read
it back; on a gateway's Pi that cost several milliseconds per request per
layer, more than many of the polled routes themselves. Here each layer only
wraps ``send`` to edit the response's start message, so a streamed or file
response passes through untouched.
"""

import uuid

from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from src.infrastructure.server.request_context import client_ip_var, request_id_var


def _client_ip(request: Request) -> str:
    """Resolve the client IP, preferring the proxy headers Caddy sets.

    Caddy sets ``X-Real-IP`` to the immediate peer and ``X-Forwarded-For`` to the
    forwarding chain (first hop = original client). Falls back to the direct
    socket peer when neither header is present (e.g. direct-to-uvicorn in dev).
    """
    real_ip = request.headers.get("X-Real-IP")
    if real_ip:
        return real_ip.strip()
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


class RequestIdMiddleware:
    """Middleware to generate and propagate request IDs.

    - Reads X-Request-ID from incoming request headers
    - Generates a new UUID if not provided
    - Sets request ID in context for use throughout request
    - Adds X-Request-ID to response headers
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())

        async def send_with_request_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)

        # Visible to everything below this layer for the life of the request,
        # and restored once it completes so one request's values never
        # outlive it. Not restored when the request raises: the exception
        # travels out to the outermost error handler, which writes the 500
        # and its error record under the request id, so the id must still be
        # set when it gets there. A server runs each request in a task of its
        # own, which ends with it.
        request_id_token = request_id_var.set(request_id)
        client_ip_token = client_ip_var.set(_client_ip(request))
        await self.app(scope, receive, send_with_request_id)
        client_ip_var.reset(client_ip_token)
        request_id_var.reset(request_id_token)


class CacheControlMiddleware:
    """Set aggressive caching for immutable hashed assets.

    ``/assets/`` is also the prefix of SPA routes (``/assets/devices/:id``), which
    the catch-all answers with index.html marked ``no-store``. A response that
    already states its own Cache-Control keeps it: stamping the SPA shell
    immutable pins a device page to one build's bundle for a year.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not Request(scope).url.path.startswith("/assets/"):
            await self.app(scope, receive, send)
            return

        async def send_with_cache_control(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                if "cache-control" not in headers:
                    headers["Cache-Control"] = "public, max-age=31536000, immutable"
            await send(message)

        await self.app(scope, receive, send_with_cache_control)
