# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What a role may call: the operations whose declared minimum role it meets.

``/auth/me`` serves this as ``can``, so a console, a dashboard or an agent
knows what its caller may do before trying, from the same declarations the
per-route check enforces. An operation is ``"METHOD /path"`` with the path
as the route declares it; only routes in the API schema count.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi.routing import APIRoute

from src.api.authz.route_roles import route_min_role

if TYPE_CHECKING:
    from collections.abc import Iterable

    from starlette.routing import BaseRoute

    from src.core.auth.roles import Role

_NOT_OPERATIONS = frozenset({"HEAD", "OPTIONS"})


def allowed_operations(routes: Iterable[BaseRoute], role: Role) -> list[str]:
    """Every operation *role* may call, sorted. A route that declares no role is refused to all, so it is left out."""
    allowed: set[str] = set()
    for route in routes:
        if not isinstance(route, APIRoute) or not route.include_in_schema:
            continue
        minimum = route_min_role(route)
        if minimum is None or not role.at_least(minimum):
            continue
        allowed.update(f"{method} {route.path}" for method in route.methods or () if method not in _NOT_OPERATIONS)
    return sorted(allowed)
