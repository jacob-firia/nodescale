# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""``GET /nodes/{id}/links``: the device page's Links section (``src/mesh/device_links.py``)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies import get_mesh_service, get_node_registry
from src.core.devices.records import NodeConfig
from src.infrastructure.errors import ApiError, api_error_handler
from src.infrastructure.store import get_store
from src.infrastructure.store.store import Store
from src.mesh.device_links import MeshLink
from tests._signed_in import sign_in

pytestmark = pytest.mark.unit

DEVICE = "00:00:5E:EF:10:00:00:0B"
COPROC_MAC = "00:00:5E:EF:10:00:00:08"


def _client(links: list[MeshLink], last_seen: float | None) -> TestClient:
    from src.api.routers.node_routes_links import router

    store = Store()
    store.register(NodeConfig)
    store.put(NodeConfig, "N-1", NodeConfig(node_id="N-1", device_id=DEVICE, name="N-1"), source="t")
    mesh_service = MagicMock()
    mesh_service.device_links.side_effect = lambda device_id: links if device_id == DEVICE else []
    node = SimpleNamespace(connectivity=SimpleNamespace(last_seen=last_seen))
    registry: Any = MagicMock()
    registry.get.side_effect = lambda device_id: node if device_id == DEVICE else None

    app = sign_in(FastAPI())
    app.add_exception_handler(ApiError, api_error_handler)  # type: ignore[arg-type]
    app.include_router(router, prefix="/api/v1/nodes")
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_mesh_service] = lambda: mesh_service
    app.dependency_overrides[get_node_registry] = lambda: registry
    return TestClient(app)


def test_a_moved_device_lists_its_active_link_then_the_one_it_left() -> None:
    links = [
        MeshLink("subghz", DEVICE, DEVICE, "fd12:3456::200:5eef:1000:b", 1_790_000_600.0, True),
        MeshLink("2p4ghz", COPROC_MAC, DEVICE, "fdde:ad00:beef::9", 1_790_000_100.0, False),
    ]
    body = _client(links, last_seen=1_790_000_700.0).get("/api/v1/nodes/N-1/links").json()["data"]

    assert [(link["mesh"], link["linkMac"], link["active"]) for link in body] == [
        ("subghz", DEVICE, True),
        ("2p4ghz", COPROC_MAC, False),
    ]
    assert body[0]["lastHeard"].startswith("2026-09-21T")
    assert body[0]["lastHeard"] > body[1]["lastHeard"]


def test_an_unknown_node_is_not_found() -> None:
    assert _client([], None).get("/api/v1/nodes/N-9/links").status_code == 404
