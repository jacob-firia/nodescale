# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for per-request operator-attribution capture.

``RequestIdMiddleware`` captures the client IP (from the proxy headers Caddy
sets) and ``AuthMiddleware`` captures the authenticated username + auth source
into request-scoped contextvars. The command-emission path reads those values
when stamping ``DeviceEvent`` / ``Command`` records, so the cloud
``audit.command_issued`` log line can answer "which human, from where".

Two layers are covered:

1. ``_client_ip`` precedence in isolation — X-Real-IP, then the first hop of
   X-Forwarded-For, then the socket peer.
2. End-to-end capture through a minimal app — the contextvars resolve to the
   right actor / auth_source per auth mode (dev-bypass, cloud header, and a
   cookie session — including one minted from a cloud assertion).
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.middleware.auth import AuthMiddleware
from src.api.middleware.request import RequestIdMiddleware, _client_ip
from src.infrastructure.auth.session_store import SessionStore
from src.infrastructure.config import reset_settings
from src.infrastructure.server.request_context import (
    get_actor,
    get_auth_source,
    get_client_ip,
)

pytestmark = pytest.mark.unit


def _request(headers: dict[str, str], client_host: str | None = "9.9.9.9") -> Any:
    """A minimal stand-in for a Starlette Request for _client_ip."""
    req = MagicMock()
    req.headers = headers
    req.client = None if client_host is None else MagicMock(host=client_host)
    return req


# ── _client_ip precedence ────────────────────────────────────────────────────


def test_client_ip_prefers_x_real_ip() -> None:
    assert _client_ip(_request({"X-Real-IP": "10.0.2.37"})) == "10.0.2.37"


def test_client_ip_falls_back_to_forwarded_for_first_hop() -> None:
    # First hop is the original client; the rest is the proxy chain.
    assert _client_ip(_request({"X-Forwarded-For": "203.0.113.5, 10.0.0.1"})) == "203.0.113.5"


def test_client_ip_falls_back_to_socket_peer() -> None:
    assert _client_ip(_request({}, client_host="192.168.1.50")) == "192.168.1.50"


def test_client_ip_unknown_when_no_peer() -> None:
    assert _client_ip(_request({}, client_host=None)) == "unknown"


# ── end-to-end middleware capture ────────────────────────────────────────────


#: The trusted cloud origin these tests set (API_CLOUD_TRUSTED_ORIGINS, empty
#: by default) — check_cloud_auth honors X-Cloud-User only from that origin.
_CLOUD_PROXY_IP = "192.0.2.10"


class _CloudProxyPeer:
    """ASGI shim that presents the request as arriving from the cloud proxy.

    starlette 0.27's TestClient hardcodes the peer as ('testclient', 50000)
    and offers no override (the `client=` kwarg arrived in 0.28), so this is
    how a test says "this request came from the cloud" — which check_cloud_auth
    now requires before honoring X-Cloud-User.
    """

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] == "http":
            scope = dict(scope, client=(_CLOUD_PROXY_IP, 50000))
        await self.app(scope, receive, send)


def _capture_client(monkeypatch: Any, *, dev_disable_auth: str) -> TestClient:
    """Minimal app wiring RequestIdMiddleware + AuthMiddleware around a route
    that echoes the captured attribution contextvars."""
    monkeypatch.setenv("DEV_DISABLE_AUTH", dev_disable_auth)
    monkeypatch.setenv("API_CLOUD_TRUSTED_ORIGINS", _CLOUD_PROXY_IP)
    reset_settings()

    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(AuthMiddleware)
    app.state.session_store = SessionStore()

    @app.get("/api/v1/whoami")
    async def whoami() -> dict[str, str]:
        return {
            "actor": get_actor(),
            "client_ip": get_client_ip(),
            "auth_source": get_auth_source(),
        }

    _ = whoami
    return TestClient(_CloudProxyPeer(app))


def test_dev_bypass_captures_dev_actor(monkeypatch: Any) -> None:
    client = _capture_client(monkeypatch, dev_disable_auth="true")
    resp = client.get("/api/v1/whoami", headers={"X-Real-IP": "10.0.2.37"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["actor"] == "dev"
    assert body["auth_source"] == "dev"
    assert body["client_ip"] == "10.0.2.37"


def test_cloud_header_captures_email_actor(monkeypatch: Any) -> None:
    client = _capture_client(monkeypatch, dev_disable_auth="false")
    resp = client.get(
        "/api/v1/whoami",
        headers={"X-Cloud-User": "operator@example.com", "X-Real-IP": "100.64.0.1"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["actor"] == "operator@example.com"
    assert body["auth_source"] == "cloud"
    assert body["client_ip"] == "100.64.0.1"


def test_cloud_assert_session_captures_the_assertion_subject(monkeypatch: Any) -> None:
    """A session minted from a cloud assertion attributes to its subject.

    This is the attribution claim the offline lane rests on: the audit row for
    any mutating call names the developer or agent that redeemed the assertion,
    not a shared local account. `audit_log.user` is written from `get_actor()`,
    so if the middleware fell back to a generic value here, every action taken
    through this lane would land in the log indistinguishable from a
    `users.json` login — which would defeat the point of signing them.
    """
    client = _capture_client(monkeypatch, dev_disable_auth="false")
    store: SessionStore = client.app.app.state.session_store
    session_id = store.create_session(
        {
            "username": "alice@example.com:claude",
            "is_admin": False,
            "auth_source": "cloud-assert",
            "assertion_jti": "3b609374-23eb-4981-8d4f-a034550288a3",
            "agent_session_id": "8df23734-ac64-40b9-aa79-84cf314d3682",
        }
    )
    resp = client.get(
        "/api/v1/whoami",
        headers={"Cookie": f"session={session_id}", "X-Real-IP": "100.64.0.9"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["actor"] == "alice@example.com:claude"
    assert body["auth_source"] == "cloud-assert"
    assert body["client_ip"] == "100.64.0.9"
