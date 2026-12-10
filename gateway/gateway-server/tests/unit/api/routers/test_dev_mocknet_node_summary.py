# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The dev API's mock node summary, and a pack's extension of it (``mocknet_node``)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import Field

from src.api.dependencies import get_asset_tag_registry, get_mesh_service, get_mocknet_manager
from src.api.routers.dev_mocknet_routes import build_mocknet_router
from src.api.schemas.dev import MockNetNodeSummary as CoreMockNetNodeSummary
from src.core.asset_tags.use_cases.asset_tag import AssetTagRegistry
from src.infrastructure.store.dependencies import get_store
from tests._signed_in import sign_in

pytestmark = pytest.mark.unit


class MockNetNodeSummary(CoreMockNetNodeSummary):
    """Summary of a single mock node.

    Named as the core's model is, as a pack's slot model must be, so the
    OpenAPI document names the components it always has.
    """

    probe_reading: int | None = Field(None, description="The probe kind's reading")


_PROBE = SimpleNamespace(id="probe", response_models={"mocknet_node": MockNetNodeSummary})

_NODE = {
    "id": "probe-1",
    "type": "probe",
    "online": True,
    "uptime_seconds": 5,
    "lamp_status": "GREEN",
    "alarms_active": 0,
    "alarms_rtn": 0,
    "firmware": {
        "main_cur": 1.0,
        "main_set": 1.0,
        "main_pct": 100,
        "coproc_cur": 1.0,
        "coproc_set": 1.0,
        "coproc_pct": 100,
    },
    "temperatures": {},
    "probe_reading": 7,
}


def _client(packs: tuple[Any, ...]) -> TestClient:
    manager = MagicMock()
    manager.get_node_info.return_value = dict(_NODE)
    manager.list_nodes.return_value = {"nodes": [dict(_NODE)], "total": 1, "next_cursor": None}
    manager.send_command = AsyncMock(return_value={"success": True})
    mesh = MagicMock()
    mesh.poll_once = AsyncMock(return_value=1)
    app = FastAPI()
    app.include_router(build_mocknet_router(packs), prefix="/api/v1/dev")
    app.dependency_overrides[get_asset_tag_registry] = lambda: AssetTagRegistry()
    app.dependency_overrides[get_mocknet_manager] = lambda: manager
    app.dependency_overrides[get_mesh_service] = lambda: mesh
    app.dependency_overrides[get_store] = lambda: MagicMock()
    return TestClient(sign_in(app))


def _node_readings(client: TestClient) -> list[dict[str, Any]]:
    one = client.get("/api/v1/dev/mocknet/nodes/probe-1").json()["data"]
    listed = client.get("/api/v1/dev/mocknet/nodes").json()["data"]["nodes"][0]
    waited = client.post(
        "/api/v1/dev/mocknet/nodes/probe-1/command-and-wait", json={"command": "set_online", "args": {}}
    ).json()["data"]["node"]
    return [one, listed, waited]


def test_the_core_summary_carries_only_the_common_readings() -> None:
    for node in _node_readings(_client(())):
        assert node["id"] == "probe-1"
        assert "probeReading" not in node


def test_a_packs_summary_answers_every_node_route() -> None:
    for node in _node_readings(_client((_PROBE,))):
        assert node["probeReading"] == 7


def test_the_openapi_document_keeps_the_component_names() -> None:
    schemas = _client((_PROBE,)).app.openapi()["components"]["schemas"]

    assert "probeReading" in schemas["MockNetNodeSummary"]["properties"]
    assert schemas["MockNetNodeListResponse"]["properties"]["nodes"]["items"] == {
        "$ref": "#/components/schemas/MockNetNodeSummary"
    }
    assert schemas["MockNetCommandAndWaitResponse"]["properties"]["node"]["$ref"] == (
        "#/components/schemas/MockNetNodeSummary"
    )
