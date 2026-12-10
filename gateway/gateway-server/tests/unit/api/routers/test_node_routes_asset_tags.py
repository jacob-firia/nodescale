# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the per-node asset-tags route.

These tests exercise the route function in isolation through FastAPI's
``TestClient`` after mounting it under the canonical ``/api/v1/nodes``
prefix. They cover the route's two responsibilities: 404 when the node
is unknown, and successful delegation to the underlying query when the
node exists.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies import (
    get_asset_tag_registry,
    get_asset_tag_settings_repo,
)
from src.core.asset_tags.use_cases.asset_tag import AssetTagRegistry
from src.core.devices.records import NodeConfig
from src.infrastructure.errors import ApiError, api_error_handler
from src.infrastructure.store import get_store
from src.infrastructure.store.store import Store
from tests._signed_in import sign_in

pytestmark = pytest.mark.unit


WP_ID = "node-001"
DEVICE_ID = "AA:BB:CC:DD:EE:01"
MAC_A = 0x001122334455


class _FakeSettings:
    def __init__(self, threshold_dbm: float) -> None:
        self.gw_rssi_threshold_dbm = threshold_dbm


class _FakeRepo:
    def __init__(self, threshold_dbm: float) -> None:
        self._threshold = threshold_dbm

    def get_or_create_default(self) -> _FakeSettings:
        return _FakeSettings(self._threshold)


def _at(epoch: float) -> datetime:
    return datetime.fromtimestamp(epoch, tz=UTC)


def _make_store_with_configs(*configs: NodeConfig) -> Store:
    store = Store()
    store.register(NodeConfig, persistent=False)
    for cfg in configs:
        store.put(NodeConfig, cfg.node_id, cfg)
    return store


def _make_app(
    *,
    store: Store,
    registry: AssetTagRegistry,
    repo: _FakeRepo,
) -> FastAPI:
    """Build a minimal FastAPI app with the per-node asset-tag router mounted.

    Mounts the router under ``/api/v1/nodes`` so paths line up with how it
    is composed inside the real ``nodes_router``.
    """
    from src.api.routers.node_routes_asset_tags import (
        router as wp_asset_tags_router,
    )

    app = sign_in(FastAPI())
    app.add_exception_handler(ApiError, api_error_handler)
    nodes_router = APIRouter(prefix="/api/v1/nodes", tags=["Nodes"])
    nodes_router.include_router(wp_asset_tags_router)
    app.include_router(nodes_router)

    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_asset_tag_registry] = lambda: registry
    app.dependency_overrides[get_asset_tag_settings_repo] = lambda: repo

    # Provide a request_id for the api_error_handler envelope.
    @app.middleware("http")
    async def _request_id(request: Any, call_next: Any) -> Any:
        request.state.request_id = "test-req-id"
        return await call_next(request)

    return app


class TestGetNodeAssetTagsRoute:
    def test_returns_404_when_node_unknown(self) -> None:
        store = _make_store_with_configs()
        registry = AssetTagRegistry()
        repo = _FakeRepo(threshold_dbm=-60.0)

        app = _make_app(store=store, registry=registry, repo=repo)
        client = TestClient(app)

        response = client.get("/api/v1/nodes/UNKNOWN/asset-tags")

        assert response.status_code == 404
        body = response.json()
        # Problem-detail envelope from api_error_handler.
        assert body.get("type") == "urn:problem-type:node-not-found"

    def test_returns_tags_observed_by_node_with_threshold_applied(self) -> None:
        cfg = NodeConfig(
            node_id=WP_ID,
            device_id=DEVICE_ID,
            name="Row A1",
        )
        store = _make_store_with_configs(cfg)

        registry = AssetTagRegistry()
        registry.ingest(
            DEVICE_ID,
            {"tag_count": 1, "tag_mac": [MAC_A], "tag_rssi": [-50.0]},
            _at(1_700_000_000.0),
        )

        repo = _FakeRepo(threshold_dbm=-60.0)
        app = _make_app(store=store, registry=registry, repo=repo)
        client = TestClient(app)

        response = client.get(f"/api/v1/nodes/{WP_ID}/asset-tags")

        assert response.status_code == 200
        payload = response.json()
        # Camel-cased response envelope.
        data = payload["data"]
        assert data["nodeId"] == DEVICE_ID
        assert data["thresholdDbm"] == -60.0
        assert len(data["tags"]) == 1
        assert data["tags"][0]["mac"] == "00:11:22:33:44:55"
        assert data["tags"][0]["lastRssiDbm"] == -50.0
        assert data["tags"][0]["sightingCount"] == 1
