# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for POST /api/v1/dev/wait-for: the node target, validation, and a pack's targets.

A pack adds targets with a subclass of the request in the ``wait_for`` slot;
a probe pack stands in for one here, with stubbed dependencies.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, ClassVar, Literal
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import Field

from src.api.dependencies import get_mesh_service, get_mocknet_manager
from src.api.routers.dev_routes import build_dev_router
from src.api.schemas.dev_requests import WaitForRequest as CoreWaitForRequest
from tests._signed_in import sign_in

pytestmark = pytest.mark.unit


class WaitForRequest(CoreWaitForRequest):
    """A pack's wait-for: the core's node target, a reading of its nodes, and a site target.

    Named as the core's model is, as a pack's slot model must be.
    """

    observables: ClassVar[dict[str, frozenset[str]]] = {
        "node": frozenset({"online", "probe_reading"}),
        "site": frozenset({"state"}),
    }

    target: Literal["node", "site"] = Field(..., description="What to observe")


_PROBE = SimpleNamespace(id="probe", response_models={"wait_for": WaitForRequest})


def _client(
    *, packs: tuple[Any, ...] = (), node: dict[str, Any] | None = None, observer: Any = None
) -> tuple[TestClient, MagicMock]:
    manager = MagicMock()
    manager.get_node_info.return_value = node if node is not None else {"online": True}
    mesh_service = MagicMock()
    mesh_service.poll_once = AsyncMock(return_value=1)
    app = sign_in(FastAPI())
    app.include_router(build_dev_router(packs))
    if observer is not None:
        app.state.wait_for_site = observer
    app.dependency_overrides[get_mesh_service] = lambda: mesh_service
    app.dependency_overrides[get_mocknet_manager] = lambda: manager
    return TestClient(app), mesh_service


def test_wait_for_node_matches_online_flag() -> None:
    """wait-for node online==false matches once get_node_info reports offline."""
    client, mesh_service = _client(node={"online": False})
    resp = client.post(
        "/api/v1/dev/wait-for",
        json={"target": "node", "field": "online", "equals": False, "deviceId": "tst_node-2"},
    )

    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["matched"] is True
    assert data["observed"] == "False"
    assert data["attempts"] == 1
    mesh_service.poll_once.assert_awaited()


def test_wait_for_unsupported_field_is_400() -> None:
    """An observable field not valid for the target is rejected with 400."""
    client, _ = _client()
    resp = client.post("/api/v1/dev/wait-for", json={"target": "node", "field": "bogus", "equals": "x"})

    assert resp.status_code == 400
    assert "not supported" in resp.json()["detail"].lower()


def test_wait_for_a_target_no_pack_adds_is_400() -> None:
    """The core's request knows the node target alone."""
    client, _ = _client()
    resp = client.post("/api/v1/dev/wait-for", json={"target": "site", "field": "state", "equals": "x"})

    assert resp.status_code == 400
    assert "target 'site' is not supported" in resp.json()["detail"]


def test_wait_for_node_requires_node_id() -> None:
    """A node target without a device_id is rejected with 400."""
    client, _ = _client()
    resp = client.post("/api/v1/dev/wait-for", json={"target": "node", "field": "online", "equals": True})

    assert resp.status_code == 400
    assert "device_id is required" in resp.json()["detail"].lower()


def test_a_packs_node_reading_is_waited_on() -> None:
    """A pack's subclass widens what a node target observes."""
    client, _ = _client(packs=(_PROBE,), node={"online": True, "probe_reading": 29.94})
    resp = client.post(
        "/api/v1/dev/wait-for",
        json={"target": "node", "field": "probe_reading", "equals": 30.0, "tolerance": 0.5, "deviceId": "probe-1"},
    )

    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["matched"] is True


def test_a_packs_target_asks_the_observer_it_set() -> None:
    """A target that is not a node reads app.state.wait_for_<target>."""
    observer = AsyncMock(return_value="normal")
    client, _ = _client(packs=(_PROBE,), observer=observer)
    resp = client.post(
        "/api/v1/dev/wait-for",
        json={"target": "site", "field": "state", "equals": "normal", "forceCheck": True},
    )

    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["matched"] is True
    observer.assert_awaited_once_with("state", force_check=True)


def test_a_packs_target_without_its_observer_is_503() -> None:
    """The target names the missing observer instead of failing on None."""
    client, _ = _client(packs=(_PROBE,))
    resp = client.post(
        "/api/v1/dev/wait-for",
        json={"target": "site", "field": "state", "equals": "normal", "timeoutSeconds": 1},
    )

    assert resp.status_code == 503
    assert "wait_for_site" in resp.text


def test_the_openapi_document_names_the_packs_request() -> None:
    client, _ = _client(packs=(_PROBE,))
    schema = client.app.openapi()["components"]["schemas"]["WaitForRequest"]

    assert schema["properties"]["target"]["enum"] == ["node", "site"]
