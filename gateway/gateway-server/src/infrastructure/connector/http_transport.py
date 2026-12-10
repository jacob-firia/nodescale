# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""POST a connector batch with httpx: bounded time, bounded reply, no redirects, no secrets in errors."""

from __future__ import annotations

import json
from typing import Any

import httpx

from src.core.connector.ports import Delivery

TIMEOUT_S = 15.0
MAX_REPLY_BYTES = 64 * 1024


class HttpTransport:
    def __init__(
        self, *, user_agent: str, timeout_s: float = TIMEOUT_S, client: httpx.AsyncClient | None = None
    ) -> None:
        # Made on the first send, not at start: building its TLS context costs the gateway's
        # start-up time for a connector most gateways never turn on.
        self._client = client
        self._timeout_s = timeout_s
        self._user_agent = user_agent

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            # A redirect is refused rather than followed: the token would go to wherever it points.
            self._client = httpx.AsyncClient(timeout=self._timeout_s, follow_redirects=False)
        return self._client

    async def post(self, url: str, token: str, body: bytes) -> Delivery:
        headers = {"Content-Type": "application/json", "User-Agent": self._user_agent}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            async with self._http().stream("POST", url, content=body, headers=headers) as response:
                reply = await _bounded_json(response)
                return Delivery(status=response.status_code, reply=reply)
        except httpx.TimeoutException:
            return Delivery(status=None, error="timed out")
        except httpx.HTTPError as e:
            # The exception's text can carry the URL; its class name says enough.
            return Delivery(status=None, error=f"no response ({type(e).__name__})")

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()


async def _bounded_json(response: httpx.Response) -> dict[str, Any] | None:
    if "json" not in response.headers.get("content-type", ""):
        return None
    chunks: list[bytes] = []
    size = 0
    async for chunk in response.aiter_bytes():
        size += len(chunk)
        if size > MAX_REPLY_BYTES:
            return None
        chunks.append(chunk)
    try:
        value = json.loads(b"".join(chunks))
    except ValueError:
        return None
    return value if isinstance(value, dict) else None
