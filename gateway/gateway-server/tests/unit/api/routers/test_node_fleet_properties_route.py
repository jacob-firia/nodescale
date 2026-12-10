# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""GET /api/v1/nodes/properties — the HTTP surface of the fleet read.

The builder is tested on its own; what only shows up at this layer is the routing: a literal path competing with
``/{node_id}``, and the query-string spelling of the two selections.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies import get_commands_manager, get_mesh_service, get_node_registry
from src.api.routers import nodes_router
from src.core.devices.records import NodeConfig
from src.infrastructure.errors import ApiError, api_error_handler
from src.infrastructure.store import get_store
from src.infrastructure.store.store import Store
from tests._signed_in import sign_in

pytestmark = pytest.mark.unit

POLL = 60.0


def _store() -> Store:
    store = Store()
    store.register(NodeConfig, persistent=False)
    for n, mac in ((1, "AA:01"), (2, "AA:02")):
        wp = f"node-00{n}"
        store.put(NodeConfig, wp, NodeConfig(node_id=wp, device_id=mac, name=f"Row {n}"))
    return store


def _client(store: Store) -> TestClient:
    app = sign_in(FastAPI())
    app.add_exception_handler(ApiError, api_error_handler)
    app.include_router(nodes_router)

    mesh = MagicMock()
    mesh.poll_interval_sec.return_value = POLL

    registry = MagicMock()
    registry.get.return_value = None  # nothing has reported yet

    commands: Any = MagicMock()
    commands.get_or_create.return_value.get_all_property_sync_states.return_value = {}

    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_mesh_service] = lambda: mesh
    app.dependency_overrides[get_node_registry] = lambda: registry
    app.dependency_overrides[get_commands_manager] = lambda: commands
    return TestClient(app)


def _get(client: TestClient, query: str = "") -> dict[str, Any]:
    response = client.get(f"/api/v1/nodes/properties{query}")
    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()["data"]
    return data


def test_the_literal_path_is_not_swallowed_by_the_node_id_route() -> None:
    """``/nodes/properties`` and ``/nodes/{node_id}`` both match this
    URL. If registration order ever changes, this request is served as a lookup
    for a node named "properties" and 404s."""
    data = _get(_client(_store()))
    assert sorted(data["nodes"]) == ["node-001", "node-002"]


def test_the_node_selection_is_comma_separated() -> None:
    data = _get(_client(_store()), "?nodes=node-002")
    assert list(data["nodes"]) == ["node-002"]


def test_an_unknown_node_comes_back_named() -> None:
    data = _get(_client(_store()), "?nodes=node-001,WP-GHOST")
    assert data["unknownNodes"] == ["WP-GHOST"]


def test_the_field_selection_is_accepted_alongside_the_node_selection() -> None:
    data = _get(_client(_store()), "?nodes=node-001&fields=envsns.heater_en")
    assert list(data["nodes"]) == ["node-001"]


def test_a_node_that_never_reported_is_unread_over_http() -> None:
    data = _get(_client(_store()))
    assert data["nodes"]["node-001"]["readStatus"] == "unread"
    assert data["nodes"]["node-001"]["properties"] == {}
