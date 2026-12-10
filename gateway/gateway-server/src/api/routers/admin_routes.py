# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Admin-only API endpoints."""

from typing import Any

from fastapi import APIRouter, Depends

from src.api.authz.require import require_role
from src.api.schemas.admin import AdminTestResponse
from src.core.auth.roles import Role
from src.infrastructure.response.envelope import ApiResponse, envelope

router = APIRouter(prefix="/api/v1/admin", tags=["Admin"])


@router.get("/test", response_model=ApiResponse[AdminTestResponse])
async def admin_test(user: dict[str, Any] = Depends(require_role(Role.OWNER))) -> ApiResponse[AdminTestResponse]:
    """Test endpoint to verify admin-only access.

    Returns 200 only for the owner role.
    """
    return envelope(
        AdminTestResponse(
            message="Admin access granted",
            user=user["username"],
            is_admin=user["is_admin"],
        )
    )
