# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The /mcp route that stands in for caddy's on a machine with no reverse proxy."""

from __future__ import annotations

from typing import TYPE_CHECKING

import httpx
import pytest
from fastapi import FastAPI

from src.api.routers.agent_host_forward import build_agent_host_router

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

pytestmark = pytest.mark.unit

AGENT_HOST = "http://127.0.0.1:8090"


class _Streamed(httpx.AsyncByteStream):
    """An answer's body arriving in pieces, as a real agent host's does.

    httpx reads a body it is given whole as soon as the response is made, and the route streams
    the raw bytes of a body nobody has read yet.
    """

    def __init__(self, *chunks: bytes) -> None:
        self._chunks = chunks

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self._chunks:
            yield chunk


def _gateway(handler: httpx.MockTransport) -> httpx.AsyncClient:
    """A client of an app that has only the forwarding route, the agent host replaced by ``handler``."""
    app = FastAPI()
    app.include_router(build_agent_host_router(AGENT_HOST + "/", transport=handler))
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost:8000")


async def test_a_request_reaches_the_agent_host_as_it_came() -> None:
    seen: list[httpx.Request] = []

    def agent_host(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            headers={"Content-Type": "application/json"},
            stream=_Streamed(b'{"jsonrpc":"2.0",', b'"id":1,"result":{}}'),
        )

    async with _gateway(httpx.MockTransport(agent_host)) as client:
        response = await client.post(
            "/mcp?x=1",
            content=b'{"jsonrpc":"2.0","id":1,"method":"tools/list"}',
            headers={
                "Authorization": "Bearer key.part.sig",
                "Origin": "http://localhost:8000",
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            },
        )

    assert response.status_code == 200
    assert response.json() == {"jsonrpc": "2.0", "id": 1, "result": {}}
    [request] = seen
    assert str(request.url) == AGENT_HOST + "/mcp?x=1"
    assert request.method == "POST"
    assert request.content == b'{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
    # The agent host checks the name the client used, and where a browser's page came from.
    assert request.headers["host"] == "localhost:8000"
    assert request.headers["origin"] == "http://localhost:8000"
    assert request.headers["authorization"] == "Bearer key.part.sig"
    assert request.headers["accept"] == "application/json, text/event-stream"


async def test_a_refusal_comes_back_with_its_challenge() -> None:
    """The console's Connect an agent page reads a 401 with a Bearer challenge as a running host."""

    def agent_host(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            headers={"WWW-Authenticate": "Bearer", "Content-Type": "application/problem+json"},
            stream=_Streamed(b'{"status":401}'),
        )

    async with _gateway(httpx.MockTransport(agent_host)) as client:
        response = await client.get("/mcp")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.headers["content-type"] == "application/problem+json"


async def test_a_stream_of_events_comes_back_whole() -> None:
    first, second = b'event: message\ndata: {"id":1}\n\n', b'event: message\ndata: {"id":2}\n\n'

    def agent_host(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, stream=_Streamed(first, second))

    async with _gateway(httpx.MockTransport(agent_host)) as client:
        response = await client.post("/mcp", content=b"{}")

    assert response.headers["content-type"] == "text/event-stream"
    assert response.content == first + second


async def test_no_agent_host_is_a_503_an_mcp_client_can_read() -> None:
    def agent_host(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    async with _gateway(httpx.MockTransport(agent_host)) as client:
        response = await client.post("/mcp", content=b"{}")

    assert response.status_code == 503
    assert response.headers["content-type"] == "application/problem+json"
    assert response.headers["retry-after"] == "5"
    assert response.json()["detail"] == "The agent host is not running"


async def test_only_mcp_is_forwarded() -> None:
    def agent_host(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"forwarded {request.url}")

    async with _gateway(httpx.MockTransport(agent_host)) as client:
        assert (await client.get("/mcp/other")).status_code == 404
        assert (await client.get("/api/health")).status_code == 404
