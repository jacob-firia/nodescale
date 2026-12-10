# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The connector's HTTP transport: the header, no redirects, a bounded reply, and errors with no secrets."""

from __future__ import annotations

import httpx
import pytest
import respx

from src.infrastructure.connector.http_transport import MAX_REPLY_BYTES, HttpTransport

URL = "https://receiver.example/in"
TOKEN = "tok-123456"  # noqa: S105 -- a test value


@respx.mock
async def test_posts_json_with_the_bearer_token() -> None:
    route = respx.post(URL).mock(return_value=httpx.Response(200, json={"resync_request": {"id": "r1"}}))
    delivery = await HttpTransport(user_agent="nodescale-gateway/1.0").post(URL, TOKEN, b'{"a":1}')
    assert delivery.ok
    assert delivery.reply == {"resync_request": {"id": "r1"}}
    request = route.calls.last.request
    assert request.headers["authorization"] == f"Bearer {TOKEN}"
    assert request.headers["content-type"] == "application/json"
    assert request.headers["user-agent"] == "nodescale-gateway/1.0"
    assert request.content == b'{"a":1}'


@respx.mock
async def test_no_token_no_header() -> None:
    route = respx.post(URL).mock(return_value=httpx.Response(204))
    delivery = await HttpTransport(user_agent="x").post(URL, "", b"{}")
    assert delivery.ok
    assert delivery.reply is None
    assert "authorization" not in route.calls.last.request.headers


@respx.mock
async def test_a_redirect_is_not_followed() -> None:
    respx.post(URL).mock(return_value=httpx.Response(307, headers={"location": "https://elsewhere.example/"}))
    other = respx.post("https://elsewhere.example/").mock(return_value=httpx.Response(200))
    delivery = await HttpTransport(user_agent="x").post(URL, TOKEN, b"{}")
    assert delivery.status == 307
    assert not delivery.ok
    assert not other.called


@respx.mock
async def test_an_oversized_or_non_json_reply_is_ignored() -> None:
    respx.post(URL).mock(
        return_value=httpx.Response(
            200, content=b'{"x":"' + b"a" * MAX_REPLY_BYTES + b'"}', headers={"content-type": "application/json"}
        )
    )
    assert (await HttpTransport(user_agent="x").post(URL, TOKEN, b"{}")).reply is None
    respx.post(URL).mock(return_value=httpx.Response(200, text="ok"))
    assert (await HttpTransport(user_agent="x").post(URL, TOKEN, b"{}")).reply is None


@pytest.mark.parametrize(
    ("raised", "error"),
    [
        (httpx.ConnectError("cannot reach https://receiver.example/in"), "no response (ConnectError)"),
        (httpx.ReadTimeout("slow"), "timed out"),
    ],
)
@respx.mock
async def test_failures_name_no_url_or_token(raised: Exception, error: str) -> None:
    respx.post(URL).mock(side_effect=raised)
    delivery = await HttpTransport(user_agent="x").post(URL, TOKEN, b"{}")
    assert delivery.status is None
    assert delivery.error == error
    assert "receiver.example" not in delivery.error
    assert TOKEN not in delivery.error
