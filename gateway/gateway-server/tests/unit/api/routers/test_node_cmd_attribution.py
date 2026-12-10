# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""End-to-end attribution capture for the raw firmware-CLI ``/cmd`` route.

The raw passthrough bypasses CommandService, so its only audit trail is the
``COMMAND_ISSUED`` DeviceEvent the route emits. These tests drive a real request
through ``RequestIdMiddleware`` + ``AuthMiddleware`` (which populate the
attribution contextvars) into the ``/cmd`` handler, and assert the emitted event
carries the authenticated operator + client IP + auth source — i.e. the
audit question "who ran this CLI verb, from where" has an answer.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies import get_mesh_service, get_sync_event_port
from src.api.middleware.auth import AuthMiddleware
from src.api.middleware.request import RequestIdMiddleware
from src.core.devices.records import NodeConfig
from src.core.observability.use_cases.event_kind import EventKind, Outcome
from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem
from src.infrastructure.auth.session_store import SessionStore
from src.infrastructure.config import reset_settings
from src.infrastructure.errors import ApiError, api_error_handler
from src.infrastructure.store import get_store
from src.infrastructure.store.store import Store
from src.testing.sync_event_port import RecordingSyncEventPort

pytestmark = pytest.mark.unit

_NODE_ID = "node-1"
_DEVICE = "AA:BB:CC:DD:EE:FF"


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


def _build_store() -> Store:
    store = Store()
    store.register(NodeConfig)
    store.put(
        NodeConfig,
        _NODE_ID,
        NodeConfig(node_id=_NODE_ID, device_id=_DEVICE, name=_NODE_ID),
        source="test_setup",
    )
    return store


def _make_app(monkeypatch: Any, sink: RecordingSyncEventPort, *, dev_disable_auth: str) -> FastAPI:
    monkeypatch.setenv("DEV_DISABLE_AUTH", dev_disable_auth)
    monkeypatch.setenv("API_CLOUD_TRUSTED_ORIGINS", _CLOUD_PROXY_IP)
    # The raw command line is an owner's; the cloud's role is the gateway's setting.
    monkeypatch.setenv("API_CLOUD_USER_ROLE", "owner")
    reset_settings()

    from src.api.routers.node_routes_cmd import router as cmd_router

    app = FastAPI()
    app.add_exception_handler(ApiError, api_error_handler)
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(AuthMiddleware)
    app.state.session_store = SessionStore()

    nodes_router = APIRouter(prefix="/api/v1/nodes")
    nodes_router.include_router(cmd_router)
    app.include_router(nodes_router)

    mesh = MagicMock()
    mesh.send_command = AsyncMock(return_value="firmware reply")
    app.dependency_overrides[get_store] = lambda: _build_store()
    app.dependency_overrides[get_mesh_service] = lambda: mesh
    app.dependency_overrides[get_sync_event_port] = lambda: sink
    return app


def test_dev_bypass_cmd_emits_attributed_event(monkeypatch: Any) -> None:
    sink = RecordingSyncEventPort()
    client = TestClient(_make_app(monkeypatch, sink, dev_disable_auth="true"))

    resp = client.post(
        f"/api/v1/nodes/{_NODE_ID}/cmd",
        json={"command": "sys reboot"},
        headers={"X-Real-IP": "10.0.2.37"},
    )

    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["output"] == "firmware reply"

    assert len(sink.emitted) == 1
    ev = sink.emitted[0]
    assert ev["event_kind"] is EventKind.COMMAND_ISSUED
    assert ev["source_kind"] is SourceKind.OPERATOR
    assert ev["source_subsystem"] is SourceSubsystem.CLI_PASSTHROUGH
    assert ev["outcome"] is Outcome.SENT
    assert ev["device_id"] == _DEVICE
    assert ev["value"] == "sys reboot"
    assert ev["source_actor"] == "dev"
    assert ev["auth_source"] == "dev"
    assert ev["client_ip"] == "10.0.2.37"


def test_cloud_header_cmd_attributes_email_and_ip(monkeypatch: Any) -> None:
    sink = RecordingSyncEventPort()
    client = TestClient(_CloudProxyPeer(_make_app(monkeypatch, sink, dev_disable_auth="false")))

    resp = client.post(
        f"/api/v1/nodes/{_NODE_ID}/cmd",
        json={"command": "mot drv 3"},
        headers={"X-Cloud-User": "operator@example.com", "X-Real-IP": "198.51.100.7"},
    )

    assert resp.status_code == 200, resp.text
    assert len(sink.emitted) == 1
    ev = sink.emitted[0]
    assert ev["source_subsystem"] is SourceSubsystem.CLI_PASSTHROUGH
    assert ev["value"] == "mot drv 3"
    assert ev["source_actor"] == "operator@example.com"
    assert ev["auth_source"] == "cloud"
    assert ev["client_ip"] == "198.51.100.7"
