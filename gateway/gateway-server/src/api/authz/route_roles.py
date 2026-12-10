# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Find the role each route declares, and write it into the OpenAPI document.

Every ``/api`` route declares a minimum role through ``require_role`` /
``min_role`` (``src.api.authz.require``), on a handler parameter, on the
decorator or once on its ``APIRouter``. All three end up as a dependency in
the route's dependency tree, so one walk finds them all.

At startup ``stamp_route_roles`` walks every route once:

- it writes the role into the route's OpenAPI operation as ``x-min-role``,
  which feeds the committed snapshots and, from them, the gateway web app's
  ``ROUTE_ROLES`` table;
- it refuses to start when a route declares two different roles, because
  which one the author meant is a guess.

``fallback.refuse_undeclared`` uses ``route_min_role`` on each request to
refuse the routes that declare nothing.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi.routing import APIRoute

from src.api.authz.require import declared_min_role
from src.core.auth.constants import is_public_path

if TYPE_CHECKING:
    from fastapi import FastAPI
    from fastapi.dependencies.models import Dependant

    from src.core.auth.roles import Role

#: The OpenAPI operation extension that carries a route's role.
X_MIN_ROLE = "x-min-role"


class RouteRoleConflictError(RuntimeError):
    """A route declares more than one role. Raised at startup, so it never serves."""


def _declared_roles(dependant: Dependant, found: set[Role]) -> None:
    for sub in dependant.dependencies:
        role = declared_min_role(sub.call)
        if role is not None:
            found.add(role)
        _declared_roles(sub, found)


def route_min_role(route: APIRoute) -> Role | None:
    """The role *route* declares, or ``None`` when it declares none.

    Raises:
        RouteRoleConflictError: the route declares two different roles.
    """
    found: set[Role] = set()
    _declared_roles(route.dependant, found)
    if len(found) > 1:
        roles = ", ".join(sorted(role.value for role in found))
        methods = ",".join(sorted(route.methods or ()))
        msg = (
            f"{methods} {route.path} declares more than one role ({roles}). "
            "Declare one: on the handler, the decorator or the router, not two of them."
        )
        raise RouteRoleConflictError(msg)
    return next(iter(found), None)


def is_guarded_api_path(path: str) -> bool:
    """True for a route path that must declare a role: under ``/api`` and not public."""
    return (path == "/api" or path.startswith("/api/")) and not is_public_path(path)


def stamp_route_roles(app: FastAPI) -> dict[int, Role | None]:
    """Write each route's role into its OpenAPI operation as ``x-min-role``.

    Call once, after every router is included. Returns the role each
    ``APIRoute`` declares (``None`` for none), keyed by ``id(route)`` because a
    route is unhashable; ``refuse_undeclared`` reads it from
    ``app.state.route_roles`` instead of walking the tree on every request.
    The routes live as long as the app, so their ids stay theirs.

    Raises:
        RouteRoleConflictError: a route declares two different roles.
    """
    roles: dict[int, Role | None] = {}
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        role = route_min_role(route)
        roles[id(route)] = role
        if role is not None:
            route.openapi_extra = {**(route.openapi_extra or {}), X_MIN_ROLE: role.value}
    # A schema built before the stamp would lack the extension.
    app.openapi_schema = None
    app.state.route_roles = roles
    return roles


def undeclared_api_routes(app: FastAPI) -> list[str]:
    """``METHOD /path`` for every guarded ``/api`` route that declares no role.

    Deny-by-default refuses each of these with a 403; listed at startup so the
    gap is seen in the log rather than found by a user.
    """
    missing: list[str] = []
    for route in app.routes:
        if isinstance(route, APIRoute) and is_guarded_api_path(route.path) and route_min_role(route) is None:
            missing.extend(f"{method} {route.path}" for method in sorted(route.methods or ()))
    return sorted(missing)
