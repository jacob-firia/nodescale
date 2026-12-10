# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Hand ``/mcp`` to the agent host when this server is its own front door.

On a gateway, caddy is the front door: its ``/mcp`` route (``deploy/agent/agent-host.caddy``)
sends an AI assistant's client to the agent host, and this server never sees the path. On a
machine with no reverse proxy (``make demo``), this server answers the console's port itself,
so ``<console origin>/mcp``, the address the console's Connect an agent page checks and gives
out, would reach the console's catch-all instead. With ``DEV_AGENT_HOST_URL`` set, this route
does what caddy's does: it passes the request on as it came, its Host, Origin and
Authorization included (the agent host checks all three), and streams the answer back as it
arrives, since Streamable HTTP may answer with server-sent events. An agent host that does not
answer is a 503 with the same problem body caddy sends.
"""

from __future__ import annotations

from typing import Final

import httpx
from fastapi import APIRouter, Request
from starlette.background import BackgroundTask
from starlette.responses import JSONResponse, Response, StreamingResponse

#: The path the agent host serves, the same one caddy routes to it.
MCP_PATH: Final = "/mcp"

#: The methods a Streamable HTTP client uses: POST for its messages, GET for a stream of the
#: server's own, DELETE to end a session.
MCP_METHODS: Final = ["GET", "POST", "DELETE"]

# Headers that describe one hop, not the request or answer, so they are not passed on (RFC 9110,
# 7.6.1). Content-Length is set again for the body as sent.
_HOP_BY_HOP: Final = frozenset(
    {
        "connection",
        "content-length",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
    }
)

# Long enough to reach a host on the loopback; no limit on reading, since a stream of events may
# stay open as long as the client keeps it.
_TIMEOUT: Final = httpx.Timeout(10.0, read=None)

_UNAVAILABLE: Final = {
    "type": "about:blank",
    "title": "Service Unavailable",
    "status": 503,
    "detail": "The agent host is not running",
}


def _passed_on(headers: list[tuple[bytes, bytes]]) -> list[tuple[bytes, bytes]]:
    return [(name, value) for name, value in headers if name.decode("latin-1").lower() not in _HOP_BY_HOP]


def build_agent_host_router(agent_host_url: str, *, transport: httpx.AsyncBaseTransport | None = None) -> APIRouter:
    """The ``/mcp`` route that forwards to the agent host at ``agent_host_url``.

    ``transport`` replaces the network, for tests.
    """
    target = agent_host_url.rstrip("/") + MCP_PATH
    router = APIRouter()

    @router.api_route(MCP_PATH, methods=MCP_METHODS, include_in_schema=False)
    async def forward_to_agent_host(request: Request) -> Response:
        client = httpx.AsyncClient(transport=transport, timeout=_TIMEOUT)
        outgoing = client.build_request(
            request.method,
            target,
            params=request.url.query or None,
            headers=_passed_on(request.headers.raw),
            content=await request.body(),
        )
        try:
            answer = await client.send(outgoing, stream=True)
        except httpx.TransportError:
            await client.aclose()
            return JSONResponse(
                status_code=503,
                content=_UNAVAILABLE,
                media_type="application/problem+json",
                headers={"Retry-After": "5"},
            )

        async def close() -> None:
            await answer.aclose()
            await client.aclose()

        response = StreamingResponse(
            answer.aiter_raw(), status_code=answer.status_code, background=BackgroundTask(close)
        )
        response.raw_headers = _passed_on(answer.headers.raw)
        return response

    return router
