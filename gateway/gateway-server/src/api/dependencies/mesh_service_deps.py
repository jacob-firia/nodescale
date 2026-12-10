# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Mesh service dependency for topology endpoints."""

from fastapi import Request

from src.api.dependencies._resolver import _resolve_from_state
from src.mesh.service import MeshService


async def get_mesh_service(request: Request) -> MeshService:
    """Get MeshService singleton from app.state.

    Returns:
        MeshService instance

    Raises:
        ApiError: 503 if service not initialized
    """
    return _resolve_from_state(request, "mesh_service", MeshService)
