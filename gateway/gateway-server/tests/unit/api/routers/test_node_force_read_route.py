# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for POST /api/v1/nodes/{node_id}/force-read.

Covers: 404 on unknown node, happy-path enqueue via enqueue_force_read,
and the no-queue fallback that returns a graceful message instead of 500.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies import get_mesh_service
from src.core.devices.records import NodeConfig
from src.infrastructure.errors import ApiError, api_error_handler
from src.infrastructure.store import get_store
from src.infrastructure.store.store import Store
from tests._signed_in import sign_in

pytestmark = pytest.mark.unit

WP_ID = "node-001"
DEVICE_MAC = "AA:BB:CC:DD:EE:FF"


def _make_store(node_id: str, device_id: str) -> Store:
    store = Store()
    store.register(NodeConfig, persistent=False)
    store.put(NodeConfig, node_id, NodeConfig(node_id=node_id, device_id=device_id, name="Test"))
    return store


def _make_app(store: Store, mesh_service: Any) -> FastAPI:
    from src.api.routers.event_log_routes import router as event_log_router

    app = sign_in(FastAPI())
    app.add_exception_handler(ApiError, api_error_handler)
    # Mount under the canonical nodes prefix to match production routing.
    nodes = APIRouter(prefix="/api/v1/nodes")
    nodes.include_router(event_log_router)
    app.include_router(nodes)
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_mesh_service] = lambda: mesh_service
    return app


def test_force_read_unknown_node_returns_404() -> None:
    store = _make_store(WP_ID, DEVICE_MAC)
    mesh_service = MagicMock()
    mesh_service.enqueue_force_read = MagicMock(return_value=True)
    client = TestClient(_make_app(store, mesh_service))

    response = client.post(
        "/api/v1/nodes/WP-UNKNOWN/force-read",
        json={"targets": {"envsns": ["air_temp"]}},
    )

    assert response.status_code == 404
    mesh_service.enqueue_force_read.assert_not_called()


def test_force_read_known_node_enqueues() -> None:
    store = _make_store(WP_ID, DEVICE_MAC)
    mesh_service = MagicMock()
    mesh_service.enqueue_force_read = MagicMock(return_value=True)
    client = TestClient(_make_app(store, mesh_service))

    response = client.post(
        f"/api/v1/nodes/{WP_ID}/force-read",
        json={"targets": {"envsns": ["air_temp", "humidity", "sensor_ok"]}},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["data"]["mac"] == DEVICE_MAC
    assert body["data"]["queued"] == {"envsns": ["air_temp", "humidity", "sensor_ok"]}
    mesh_service.enqueue_force_read.assert_called_once_with(
        DEVICE_MAC, {"envsns": ["air_temp", "humidity", "sensor_ok"]}
    )


def test_force_read_returns_message_when_queue_missing() -> None:
    store = _make_store(WP_ID, DEVICE_MAC)
    mesh_service = MagicMock()
    mesh_service.enqueue_force_read = MagicMock(return_value=False)
    client = TestClient(_make_app(store, mesh_service))

    response = client.post(
        f"/api/v1/nodes/{WP_ID}/force-read",
        json={"targets": {"envsns": ["air_temp"]}},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["data"]["mac"] == DEVICE_MAC
    assert body["data"]["queued"] == {}
    assert "not configured" in body["data"]["message"].lower()
