# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Authentication FastAPI dependencies.

Singletons (SessionStore, AuthManager) are constructed in the composition
root (the lifespan in ``src/app.py``) and stored on ``app.state``.
This module only resolves them via the shared helper.

No module-level mutable state — all lookups go through `app.state`
so tests get fresh instances per app factory call.
"""

from __future__ import annotations

from typing import Any, cast

from fastapi import Request  # noqa: TC002

from src.api.dependencies._resolver import _resolve_from_state
from src.core.auth.exceptions import ForbiddenException, SessionNotFoundException
from src.core.auth.roles import Role, role_of
from src.core.auth.use_cases.auth_service import AuthManager
from src.infrastructure.auth.session_store import SessionStore


def get_session_store(request: Request) -> SessionStore:
    """Get the SessionStore singleton from app state.

    Raises:
        ApiError(503): if the session store is not initialized.
    """
    return _resolve_from_state(request, "session_store", SessionStore)


def get_auth_manager(request: Request) -> AuthManager:
    """Get the AuthManager singleton from app state.

    Raises:
        ApiError(503): if the auth manager is not initialized.
    """
    return _resolve_from_state(request, "auth_manager", AuthManager)


async def get_current_user(request: Request) -> dict[str, Any]:
    """Get current authenticated user from request.

    Reads the user dict injected by `AuthMiddleware` onto `request.state`.

    Raises:
        SessionNotFoundException: if no authenticated user exists.
    """
    if not hasattr(request.state, "user") or request.state.user is None:
        raise SessionNotFoundException()
    return cast("dict[str, Any]", request.state.user)


async def require_admin(request: Request) -> dict[str, Any]:
    """Require the current user to hold the owner role.

    Kept for the callers not yet moved to ``require_role(Role.OWNER)``.
    "Admin" now means the owner role, read
    through ``role_of``, so a user dict with a ``role`` and one with only the
    legacy ``is_admin`` flag are judged the same way. It carries the owner role
    as its declaration, so a route still guarded by it counts as declaring
    ``owner`` for deny-by-default and ``x-min-role``.

    Raises:
        SessionNotFoundException: if there is no authenticated user (401).
        ForbiddenException: if the user is authenticated but not an owner (403).
    """
    user = await get_current_user(request)
    held = role_of(user)
    if held is not Role.OWNER:
        raise ForbiddenException(role=held.value, required_role=Role.OWNER.value)
    return user


# Read by ``src.api.authz.require.declared_min_role`` (the attribute name is
# ``require.MIN_ROLE_ATTR``; not imported here, since ``require`` imports this
# module).
require_admin.min_role = Role.OWNER  # type: ignore[attr-defined]
