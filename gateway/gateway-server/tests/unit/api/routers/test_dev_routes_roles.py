# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Every dev and mock-network route declares the owner role.

Dev routes reset state, inject faults and drive the mock fleet, so only the
owner may call them. The dev router includes sub-routers owned by other files
(``dev_wsbrd_routes``, and the routers a pack adds); this checks the routes
defined in the dev, dev-sync and mock-network modules, as mounted, and that
none of them carries two different roles.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from fastapi.routing import APIRoute

from src.api.authz.require import declared_min_role
from src.api.routers.dev_mocknet_routes import router as mocknet_router
from src.api.routers.dev_routes import router as dev_router
from src.api.routers.dev_sync_routes import router as dev_sync_router
from src.core.auth.roles import Role

if TYPE_CHECKING:
    from fastapi import APIRouter
    from fastapi.dependencies.models import Dependant

pytestmark = pytest.mark.unit

_MODULES = {
    "src.api.routers.dev_routes",
    "src.api.routers.dev_sync_routes",
    "src.api.routers.dev_mocknet_routes",
}


def _roles(dependant: Dependant) -> set[Role]:
    found: set[Role] = set()
    for dep in dependant.dependencies:
        role = declared_min_role(dep.call)
        if role is not None:
            found.add(role)
        found |= _roles(dep)
    return found


def _own_routes(router: APIRouter) -> list[APIRoute]:
    return [r for r in router.routes if isinstance(r, APIRoute) and r.endpoint.__module__ in _MODULES]


@pytest.mark.parametrize(
    "router",
    [dev_router, mocknet_router, dev_sync_router],
    ids=["dev", "mocknet", "sync"],
)
def test_every_dev_route_declares_owner(router: APIRouter) -> None:
    routes = _own_routes(router)
    assert routes
    wrong = {
        f"{sorted(r.methods)} {r.path}": _roles(r.dependant) for r in routes if _roles(r.dependant) != {Role.OWNER}
    }
    assert wrong == {}


def test_the_mounted_dev_router_covers_sync_and_mocknet_as_owner() -> None:
    paths = {r.path: _roles(r.dependant) for r in _own_routes(dev_router)}
    assert paths["/api/v1/dev/mocknet/status"] == {Role.OWNER}
    assert paths["/api/v1/dev/mocknet/toggle"] == {Role.OWNER}
    assert paths["/api/v1/dev/sync/seed-divergence"] == {Role.OWNER}
    assert paths["/api/v1/dev/poll"] == {Role.OWNER}
