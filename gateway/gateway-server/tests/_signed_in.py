# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Sign a test app in, for tests that mount routers on a bare ``FastAPI()``.

Every gateway route declares a minimum role, and the role check reads the
signed-in user through ``get_current_user``, which the auth middleware fills.
A bare app has no middleware, so a test that only exercises a route's
behaviour signs the app in with ``sign_in(app)``: every request then arrives as
a user holding *role* (owner by default, who may call every route). A test
about who may call a route uses the real middleware and sessions instead.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.api.authz import Role
from src.api.dependencies.auth_deps import get_current_user

if TYPE_CHECKING:
    from fastapi import FastAPI


def signed_in_user(role: Role = Role.OWNER) -> dict[str, Any]:
    """A signed-in user record holding *role*."""
    name = f"test-{role.value}"
    return {"username": name, "role": role.value, "is_admin": role is Role.OWNER, "display_name": name}


def sign_in(app: FastAPI, role: Role = Role.OWNER) -> FastAPI:
    """Make every request to *app* arrive signed in as a user holding *role*; returns *app*."""
    user = signed_in_user(role)
    app.dependency_overrides[get_current_user] = lambda: user
    return app
