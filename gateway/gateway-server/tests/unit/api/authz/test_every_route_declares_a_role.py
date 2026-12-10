# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Every non-public /api route of the reference application declares its minimum role.

Deny-by-default answers 403 for a route that declares none, so a route added
without a role would ship broken for everyone; this catches it before it does.
"""

from __future__ import annotations

import pytest
from fastapi.routing import APIRoute

from src.api.authz.route_roles import route_min_role
from src.core.auth.constants.auth_constants import is_public_path
from src.infrastructure.config import reset_settings

pytestmark = pytest.mark.unit


def test_every_api_route_declares_a_role() -> None:
    from src.composition.demo import create_app

    reset_settings()
    app = create_app()
    undeclared = sorted(
        f"{','.join(sorted(route.methods or ()))} {route.path}"
        for route in app.routes
        if isinstance(route, APIRoute)
        and route.path.startswith("/api")
        and not is_public_path(route.path)
        and route_min_role(route) is None
    )
    assert undeclared == []
