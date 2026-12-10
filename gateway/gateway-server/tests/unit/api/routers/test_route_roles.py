# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Every route in the node, commissioning, command and alarm routers declares its minimum role.

Reads are ``viewer``; acting on a node (commands, mutations, acknowledgements,
commissioning writes) is ``operator``; the asset-tag demo sighting controls are
``owner``. The table below sets the roles, route by route. A route added to one
of these routers without a row here fails ``test_every_route_has_a_row``, so a
new route can't ship bare.

Routers the composition root builds from the packs' models (``build_*``) are
built here with the core's models.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from src.api.authz.require import declared_min_role
from src.api.routers import (
    alarm_routes,
    asset_tag_routes,
    bulk_commissioning_routes,
    command_routes,
    commissioning_routes,
    device_event_routes,
    device_view_model_routes,
    event_log_routes,
    monitoring_routes,
    node_advanced_routes,
    node_fleet_properties_routes,
    node_routes_alarms,
    node_routes_asset_tags,
    node_routes_bulk,
    node_routes_cmd,
    node_routes_device,
    node_routes_links,
    node_routes_list,
    node_routes_log,
    node_routes_mutations,
    node_routes_notes,
    node_routes_poll_schedule,
    node_routes_topology,
    overlay_routes,
)
from src.core.auth.exceptions import ForbiddenException
from src.core.auth.roles import Role
from src.core.devices.schemas.node import NodeSummaryFlat
from tests._signed_in import sign_in

V, OP, OW = Role.VIEWER, Role.OPERATOR, Role.OWNER

# (module, router attribute or builder) -> {"METHOD path-as-declared-on-the-router": role}
EXPECTED: dict[tuple[str, str], dict[str, Role]] = {
    ("node_advanced_routes", "router"): {
        "GET /{node_id}/advanced/schema": V,
        "GET /{node_id}/advanced/values": V,
        "POST /{node_id}/advanced/refresh": OP,
        "PATCH /{node_id}/advanced/properties/{feature_set}/{property_name}": OP,
    },
    ("node_fleet_properties_routes", "router"): {"GET /properties": V},
    ("node_routes_alarms", "router"): {
        "GET /{node_id}/history": V,
        "GET /{node_id}/alarms": V,
        "POST /{node_id}/acknowledge": OP,
        "POST /{node_id}/acknowledge-all": OP,
        "POST /{node_id}/clear-rtn": OP,
    },
    ("node_routes_alarms", "build_node_alarm_history_router"): {"GET /{node_id}/alarm-history": V},
    ("node_routes_asset_tags", "router"): {"GET /{node_id}/asset-tags": V},
    ("node_routes_bulk", "build_node_bulk_router"): {"POST /bulk/properties": OP},
    ("node_routes_cmd", "router"): {"POST /{node_id}/cmd": OP},
    ("node_routes_device", "router"): {
        "POST /{node_id}/identify": OP,
        "POST /{node_id}/reboot": OP,
        "POST /{node_id}/reset-mesh-stats": OP,
        "GET /{node_id}/properties/sync": V,
    },
    ("node_routes_device", "build_commission_router"): {"POST /{node_id}/commission": OP},
    ("node_routes_links", "router"): {"GET /{node_id}/links": V},
    ("node_routes_list", "router"): {"GET /{node_id}/temperature-trends": V},
    ("node_routes_list", "build_node_list_router"): {
        "GET /": V,
        "GET /{node_id}": V,
    },
    ("node_routes_mutations", "router"): {
        "PUT /{node_id}/name": OP,
        "PATCH /{node_id}/detached": OP,
        "PATCH /{node_id}/commissioned": OP,
        "PUT /{node_id}/properties": OP,
        "POST /bulk/delete-offline": OP,
        "DELETE /{node_id}": OP,
    },
    ("node_routes_log", "router"): {
        "GET /{node_id}/log": OP,
        "POST /{node_id}/log/read": OP,
    },
    ("node_routes_notes", "router"): {
        "GET /{node_id}/notes": V,
        "POST /{node_id}/notes": OP,
        "DELETE /{node_id}/notes/{note_id}": OP,
    },
    ("node_routes_poll_schedule", "router"): {"GET /{node_id}/poll-schedule": V},
    ("node_routes_topology", "router"): {"GET /topology": V},
    ("alarm_routes", "router"): {"POST /api/v1/alarms/{alarm_id}/acknowledge": OP},
    ("alarm_routes", "build_alarm_list_router"): {
        "GET /api/v1/alarms": V,
        "GET /api/v1/alarms/counts": V,
    },
    ("asset_tag_routes", "router"): {
        "GET /api/v1/asset-tags": V,
        "GET /api/v1/asset-tags/settings": V,
        "PUT /api/v1/asset-tags/settings": OP,
        "GET /api/v1/asset-tags/{mac}/observations": V,
        "PUT /api/v1/asset-tags/{mac}/commission": OP,
        "DELETE /api/v1/asset-tags/{mac}/commission": OP,
        "GET /api/v1/asset-tags/demo": V,
        "POST /api/v1/asset-tags/demo/sightings": OW,
        "DELETE /api/v1/asset-tags/demo/sightings": OW,
    },
    ("asset_tag_routes", "build_asset_tag_types_router"): {"GET /api/v1/asset-tags/types": V},
    ("bulk_commissioning_routes", "router"): {
        "POST /bulk/set-install-params": OP,
        "GET /bulk/jobs/{job_id}": V,
        "POST /bulk/jobs/{job_id}/cancel": OP,
        "GET /bulk/jobs": V,
    },
    ("commissioning_routes", "build_commissioning_router"): {
        "GET /api/v1/commissioning/discovered-nodes": V,
        "GET /api/v1/commissioning/summary": V,
        "GET /api/v1/commissioning/{node_id}/checklist": V,
    },
    ("command_routes", "router"): {
        "GET /api/v1/commands/{command_id}": V,
        "GET /api/v1/commands/{command_id}/events": V,
        "GET /api/v1/commands": V,
        "DELETE /api/v1/commands/{command_id}": OP,
    },
    ("device_event_routes", "router"): {
        "GET /{device_id}/events": V,
        "GET /{device_id}/commands": V,
    },
    ("event_log_routes", "router"): {
        "GET /{node_id}/event-log": V,
        "GET /{node_id}/nv-config": V,
        "POST /{node_id}/force-read": OP,
    },
    ("monitoring_routes", "router"): {"GET /api/v1/monitoring/temperature-trends": V},
    ("monitoring_routes", "build_dashboard_router"): {"GET /api/v1/monitoring/dashboard": V},
    ("overlay_routes", "router"): {
        "POST /api/v1/overlays": OP,
        "GET /api/v1/overlays/image": V,
        "GET /api/v1/overlays": V,
        "PATCH /api/v1/overlays": OP,
        "DELETE /api/v1/overlays": OP,
    },
}

_MODULES = {
    m.__name__.rsplit(".", 1)[1]: m
    for m in (
        alarm_routes,
        asset_tag_routes,
        bulk_commissioning_routes,
        command_routes,
        commissioning_routes,
        device_event_routes,
        device_view_model_routes,
        event_log_routes,
        monitoring_routes,
        overlay_routes,
        node_advanced_routes,
        node_fleet_properties_routes,
        node_routes_alarms,
        node_routes_asset_tags,
        node_routes_bulk,
        node_routes_cmd,
        node_routes_device,
        node_routes_links,
        node_routes_list,
        node_routes_mutations,
        node_routes_log,
        node_routes_notes,
        node_routes_poll_schedule,
        node_routes_topology,
    )
}

#: Arguments a builder needs beyond its defaults: the core's models.
_BUILD_ARGS: dict[str, tuple[Any, ...]] = {"build_node_list_router": (NodeSummaryFlat,)}


def _declared_roles(route: APIRoute) -> set[Role]:
    """Every role a route declares, on the decorator or on a handler parameter."""
    roles: set[Role] = set()
    stack = list(route.dependant.dependencies)
    while stack:
        dep = stack.pop()
        role = declared_min_role(dep.call)
        if role is not None:
            roles.add(role)
        stack.extend(dep.dependencies)
    return roles


def _routes(router: APIRouter) -> dict[str, APIRoute]:
    out: dict[str, APIRoute] = {}
    for route in router.routes:
        assert isinstance(route, APIRoute), route
        for method in route.methods:
            out[f"{method} {route.path}"] = route
    return out


def _router(key: tuple[str, str]) -> APIRouter:
    module, attr = key
    found = getattr(_MODULES[module], attr)
    if attr.startswith("build_"):
        build: Callable[..., APIRouter] = found
        found = build(*_BUILD_ARGS.get(attr, ()))
    assert isinstance(found, APIRouter)
    return found


@pytest.mark.parametrize("key", sorted(EXPECTED), ids=lambda k: f"{k[0]}.{k[1]}")
def test_every_route_has_a_row(key: tuple[str, str]) -> None:
    assert set(_routes(_router(key))) == set(EXPECTED[key])


@pytest.mark.parametrize(
    ("key", "route_key", "role"),
    [(key, route_key, role) for key, rows in sorted(EXPECTED.items()) for route_key, role in rows.items()],
    ids=lambda v: v if isinstance(v, str) else None,
)
def test_route_declares_exactly_its_role(key: tuple[str, str], route_key: str, role: Role) -> None:
    assert _declared_roles(_routes(_router(key))[route_key]) == {role}


def test_view_model_router_declares_viewer() -> None:
    router = device_view_model_routes.build_device_view_model_router(())
    routes = _routes(router)
    assert set(routes) == {"GET /view-models", "GET /{device_id}/view-model"}
    for route in routes.values():
        assert _declared_roles(route) == {Role.VIEWER}


def test_no_module_imports_require_admin_any_more() -> None:
    for name, module in _MODULES.items():
        assert not hasattr(module, "require_admin"), name


def _app_as(role: str, router: APIRouter, prefix: str = "") -> TestClient:
    app = sign_in(FastAPI(), Role(role))
    app.include_router(router, prefix=prefix)
    return TestClient(app)


@pytest.mark.parametrize(
    ("module", "method", "path", "refused"),
    [
        # A viewer is refused every write before the handler runs.
        ("node_routes_cmd", "POST", "/api/v1/nodes/NODE_A/cmd", ["viewer"]),
        ("node_routes_device", "POST", "/api/v1/nodes/NODE_A/reboot", ["viewer"]),
        ("node_routes_mutations", "DELETE", "/api/v1/nodes/NODE_A", ["viewer"]),
        ("alarm_routes", "POST", "/api/v1/alarms/A1/acknowledge", ["viewer"]),
        ("command_routes", "DELETE", "/api/v1/commands/00000000-0000-0000-0000-000000000000", ["viewer"]),
        ("overlay_routes", "DELETE", "/api/v1/overlays", ["viewer"]),
    ],
)
def test_roles_below_the_minimum_are_refused(module: str, method: str, path: str, refused: list[str]) -> None:
    router = _MODULES[module].router
    prefix = "" if router.prefix else "/api/v1/nodes"
    for role in refused:
        client = _app_as(role, router, prefix)
        with pytest.raises(ForbiddenException):
            client.request(method, path, json={})
