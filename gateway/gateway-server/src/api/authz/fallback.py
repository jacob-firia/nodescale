# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Deny by default: refuse an ``/api`` route that declares no role.

Installed once as an app-wide dependency (``FastAPI(dependencies=[...])`` in
``src.app``), so it runs before every route's own dependencies. A route that
declares a role through ``require_role`` / ``min_role`` passes straight
through here and is judged by that declaration; a public path
(``is_public_path``: login, logout, assert, health, the loopback lanes)
passes too. Anything else under ``/api`` is answered 403 with the role problem
body, ``required_role: "owner"`` and the detail "This route declares no role".

So a route someone adds without a role is unreachable until it declares one,
rather than open to every signed-in user.
"""

from __future__ import annotations

from typing import Any

from fastapi.routing import APIRoute
from starlette.requests import HTTPConnection  # noqa: TC002 (FastAPI reads the annotation at runtime)

from src.api.authz.route_roles import is_guarded_api_path, route_min_role
from src.core.auth.exceptions import ForbiddenException
from src.core.auth.roles import Role, role_of

UNDECLARED_DETAIL = "This route declares no role"


def _declared(connection: HTTPConnection, route: APIRoute) -> Role | None:
    # The startup stamp's answer when there is one; a bare test app that
    # never ran the stamp walks the route itself.
    stamped: dict[int, Role | None] | None = getattr(connection.app.state, "route_roles", None)
    if stamped is not None and id(route) in stamped:
        return stamped[id(route)]
    return route_min_role(route)


async def refuse_undeclared(connection: HTTPConnection) -> None:
    """Raise a 403 when this request's route is a guarded ``/api`` route that declares no role."""
    route = connection.scope.get("route")
    if not isinstance(route, APIRoute):
        return
    if not is_guarded_api_path(route.path) or not is_guarded_api_path(connection.url.path):
        return
    if _declared(connection, route) is not None:
        return
    user: dict[str, Any] | None = getattr(connection.state, "user", None)
    role = role_of(user).value if user else None
    raise ForbiddenException(UNDECLARED_DETAIL, role=role, required_role=Role.OWNER.value)
