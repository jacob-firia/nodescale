# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""``require_role``: the one check every gateway route declares.

A route states its minimum role in one of two ways, and both are the same
dependency:

- as a parameter, when the handler needs the signed-in user:
  ``user: dict[str, Any] = Depends(require_role(Role.OPERATOR))``;
- on the decorator, when it does not:
  ``@router.post("/x", dependencies=[min_role(Role.OPERATOR)])``.

A router whose routes all share one role may declare it once on the
``APIRouter``. ``route_roles.stamp_route_roles`` finds the declaration on each
route at startup and writes it into the OpenAPI operation as ``x-min-role``;
``fallback.refuse_undeclared`` refuses any ``/api`` route that declares none.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any, cast

from fastapi import Depends

from src.api.dependencies.auth_deps import get_current_user
from src.core.auth.exceptions import ForbiddenException
from src.core.auth.roles import Role, role_of

if TYPE_CHECKING:
    from fastapi.params import Depends as DependsParam

#: The attribute a role dependency carries, read by the startup pass.
MIN_ROLE_ATTR = "min_role"

RoleDependency = Callable[..., Awaitable[dict[str, Any]]]

# One dependency per role, so every route that declares a role shares one
# callable: FastAPI then resolves it once per request, and a test can override
# ``require_role(Role.OWNER)`` in ``app.dependency_overrides``.
_DEPENDENCIES: dict[Role, RoleDependency] = {}


def require_role(minimum: Role) -> RoleDependency:
    """The dependency that admits a signed-in user holding *minimum* or more.

    It answers 401 when nobody is signed in and 403 when the user's role is
    below *minimum*, and otherwise returns the user.
    """
    existing = _DEPENDENCIES.get(minimum)
    if existing is not None:
        return existing

    # The user comes through ``Depends(get_current_user)``, not a direct call,
    # so an override of ``get_current_user`` (a test signing a bare app in)
    # reaches every role check.
    async def dependency(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        held = role_of(user)
        if not held.at_least(minimum):
            raise ForbiddenException(role=held.value, required_role=minimum.value)
        return user

    dependency.__name__ = f"require_{minimum.value}"
    dependency.__qualname__ = dependency.__name__
    setattr(dependency, MIN_ROLE_ATTR, minimum)
    _DEPENDENCIES[minimum] = dependency
    return dependency


def min_role(minimum: Role) -> DependsParam:
    """``Depends(require_role(minimum))``, for a decorator's or router's ``dependencies``."""
    return cast("DependsParam", Depends(require_role(minimum)))


def declared_min_role(call: object) -> Role | None:
    """The role *call* declares, when it is a role dependency."""
    role = getattr(call, MIN_ROLE_ATTR, None)
    return role if isinstance(role, Role) else None
