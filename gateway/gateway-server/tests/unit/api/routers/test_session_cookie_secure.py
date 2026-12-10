# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The session cookie is ``Secure`` exactly when the browser reached the gateway over HTTPS.

A gateway serves plain HTTP by default, where a ``Secure`` cookie never comes back and nobody
could stay signed in, and HTTPS when its owner adds a certificate. The request says which:
its own scheme when it arrives over HTTPS, or ``X-Forwarded-Proto`` from the proxy on the
gateway. uvicorn believes that header only from an address in ``forwarded_allow_ips`` (the
loopback), so the app here is wrapped as ``src/cli/serve/run.py`` has uvicorn wrap it, and a
client off the host that sends the header itself gets no ``Secure``.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest
import uvicorn
from fastapi.testclient import TestClient

from src.cli.serve import run
from src.infrastructure.config import reset_settings
from tests.unit.api.routers._people import PASSWORDS, people_app, write_people

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from starlette.types import ASGIApp, Receive, Scope, Send

pytestmark = pytest.mark.unit

LAN_CLIENT = "10.0.0.5"
LOCAL_PROXY = "127.0.0.1"


class _SocketPeer:
    """Puts *peer* in the scope as the socket's address, as uvicorn's server does."""

    def __init__(self, app: ASGIApp, peer: str) -> None:
        self.app = app
        self.peer = peer

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        await self.app({**scope, "client": (self.peer, 50000)}, receive, send)


@pytest.fixture
def served(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[ASGIApp]:
    """The gateway as uvicorn serves it: wrapped in the proxy-headers middleware the entry point asks for."""
    monkeypatch.delenv("FORWARDED_ALLOW_IPS", raising=False)
    users_file = tmp_path / "users.json"
    write_people(users_file)
    settings = SimpleNamespace(API_HOST="127.0.0.1", API_PORT=8080, DEV_ENABLE_RELOAD=False)
    # The entry point's own arguments, but uvicorn's logging left as the test runner has it.
    kwargs = {**run.uvicorn_kwargs(settings, {}), "log_config": None}
    config = uvicorn.Config(people_app(users_file), **kwargs)
    config.load()
    yield config.loaded_app
    reset_settings()


def _cookie_flags(served: ASGIApp, *, peer: str, base_url: str, headers: dict[str, str] | None = None) -> set[str]:
    """The attribute names of the session cookie a login sets."""
    client = TestClient(_SocketPeer(served, peer), base_url=base_url)
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": "alex.morgan", "password": PASSWORDS["alex.morgan"]},
        headers=headers or {},
    )
    assert resp.status_code == 200, resp.text
    cookie = resp.headers["set-cookie"]
    assert cookie.startswith("session=")
    return {part.strip().split("=", 1)[0].lower() for part in cookie.split(";")[1:]}


def test_over_http_the_cookie_is_not_secure(served: ASGIApp) -> None:
    flags = _cookie_flags(served, peer=LAN_CLIENT, base_url="http://gateway.local")
    assert "secure" not in flags
    assert {"httponly", "samesite"} <= flags


def test_over_https_the_cookie_is_secure(served: ASGIApp) -> None:
    assert "secure" in _cookie_flags(served, peer=LAN_CLIENT, base_url="https://gateway.local")


def test_https_forwarded_by_the_proxy_on_the_gateway_is_secure(served: ASGIApp) -> None:
    flags = _cookie_flags(
        served, peer=LOCAL_PROXY, base_url="http://gateway.local", headers={"X-Forwarded-Proto": "https"}
    )
    assert "secure" in flags


def test_https_claimed_by_a_client_off_the_host_is_not_secure(served: ASGIApp) -> None:
    flags = _cookie_flags(
        served, peer=LAN_CLIENT, base_url="http://gateway.local", headers={"X-Forwarded-Proto": "https"}
    )
    assert "secure" not in flags
