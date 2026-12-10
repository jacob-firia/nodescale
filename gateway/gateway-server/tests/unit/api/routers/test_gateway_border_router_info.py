# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""GET /api/v1/gateway/border-router: each mesh's border router, and what it can do.

The web reads this to decide, for example, whether a mesh depth is exact or
whether to offer the PAN-version refresh, instead of branching on the stack's
name. Each entry is a mesh's radio, its adapter's kind and the adapter's own
Capabilities, camel-cased.
"""

from __future__ import annotations

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from src.api.dependencies import get_current_user, get_meshes
from src.infrastructure.errors import ApiError, api_error_handler
from src.mesh.border_router.contract import Capabilities
from src.mesh.border_router.mock import MockBorderRouterAdapter
from src.mesh.border_router.radios import Mesh
from src.mesh.border_router.wsbrd import WsbrdBorderRouterAdapter
from src.mesh.coap_rpc import THREAD_TIMING
from tests._signed_in import sign_in

pytestmark = pytest.mark.unit


def _client(*meshes: Mesh) -> TestClient:
    from src.api.routers.gateway_mesh_routes import router as gateway_mesh_router

    app = sign_in(FastAPI())
    app.add_exception_handler(ApiError, api_error_handler)
    gateway = APIRouter(prefix="/api/v1/gateway")
    gateway.include_router(gateway_mesh_router)
    app.include_router(gateway)
    app.dependency_overrides[get_meshes] = lambda: meshes
    # A read: the lowest role passes it.
    app.dependency_overrides[get_current_user] = lambda: {"username": "viewer", "role": "viewer"}
    return TestClient(app)


def test_wsbrd_reports_its_kind_and_capabilities() -> None:
    response = _client(Mesh("subghz", WsbrdBorderRouterAdapter())).get("/api/v1/gateway/border-router")
    assert response.status_code == 200
    assert response.json()["data"] == [
        {
            "mesh": "subghz",
            "kind": "wsbrd",
            "capabilities": {
                "technology": "wisun",
                "passiveFullTopology": True,
                "hasParentHierarchy": True,
                "meshWideLinkMetrics": False,
                "refreshOperations": ["pan_version_increment", "rpl_dodag_version_increment"],
                "maxRoutingNodes": None,
            },
        }
    ]


def test_the_mock_says_it_is_the_mock() -> None:
    response = _client(Mesh("subghz", MockBorderRouterAdapter())).get("/api/v1/gateway/border-router")
    assert response.json()["data"][0]["kind"] == "mock"


def test_a_stack_without_refresh_verbs_reports_none() -> None:
    """An adapter shaped like a Thread border router — no parent hierarchy, no
    stack-specific verbs, a router cap — reports exactly that."""

    class _ThreadShaped(WsbrdBorderRouterAdapter):
        kind = "openthread"

        @property
        def capabilities(self) -> Capabilities:
            return Capabilities(
                technology="thread",
                passive_full_topology=False,
                has_parent_hierarchy=False,
                mesh_wide_link_metrics=True,
                refresh_operations=(),
                max_routing_nodes=32,
                logs_rcp_faults=False,
                timing=THREAD_TIMING,
                ids_are_eui64=True,
            )

    data = _client(Mesh("2p4ghz", _ThreadShaped())).get("/api/v1/gateway/border-router").json()["data"][0]
    assert data["mesh"] == "2p4ghz"
    assert data["kind"] == "openthread"
    assert data["capabilities"]["refreshOperations"] == []
    assert data["capabilities"]["hasParentHierarchy"] is False
    assert data["capabilities"]["maxRoutingNodes"] == 32


def test_two_meshes_are_listed_in_radio_order() -> None:
    meshes = (Mesh("subghz", WsbrdBorderRouterAdapter()), Mesh("2p4ghz", MockBorderRouterAdapter(technology="thread")))
    data = _client(*meshes).get("/api/v1/gateway/border-router").json()["data"]
    assert [(entry["mesh"], entry["capabilities"]["technology"]) for entry in data] == [
        ("subghz", "wisun"),
        ("2p4ghz", "thread"),
    ]


def test_every_radio_off_is_an_empty_list() -> None:
    response = _client().get("/api/v1/gateway/border-router")
    assert response.status_code == 200
    assert response.json()["data"] == []


def test_no_mesh_service_yet_is_a_problem_response_not_a_crash() -> None:
    from src.api.routers.gateway_mesh_routes import router as gateway_mesh_router

    app = sign_in(FastAPI())
    app.add_exception_handler(ApiError, api_error_handler)
    gateway = APIRouter(prefix="/api/v1/gateway")
    gateway.include_router(gateway_mesh_router)
    app.include_router(gateway)
    app.dependency_overrides[get_current_user] = lambda: {"username": "viewer", "role": "viewer"}
    response = TestClient(app).get("/api/v1/gateway/border-router")
    assert response.status_code >= 500
    assert response.headers["content-type"].startswith("application/problem+json")
