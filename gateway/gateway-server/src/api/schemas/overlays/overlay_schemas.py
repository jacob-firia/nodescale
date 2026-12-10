# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Overlay Pydantic schemas."""

from datetime import datetime
from typing import Any, Optional

from pydantic import Field

from src.core.shared.schemas.camel_model import CamelModel


class OverlayStatus(CamelModel):
    """Overlay status for GET response."""

    id: str
    name: str
    url: str
    active: bool
    last_updated: datetime
    nodes_affected: int
    health: str = Field(description="healthy, degraded, failed")
    bounds: dict[str, float]
    opacity: float = 1.0
    rotation: float = 0


class OverlayListResponse(CamelModel):
    """Response for GET /api/overlays/ endpoint."""

    overlays: list[OverlayStatus]
    total_count: int


class OverlayCreateResponse(CamelModel):
    """Response for POST /api/overlays/ endpoint."""

    id: str
    url: str
    status: str
    message: str


class OverlayUpdateRequest(CamelModel):
    """Request for PATCH /api/overlays/ endpoint."""

    enabled: Optional[bool] = None
    priority: Optional[int] = Field(None, ge=0, le=100)
    parameters: Optional[dict[str, Any]] = None


class OverlayUpdateResponse(CamelModel):
    """Response for PATCH /api/overlays/ endpoint."""

    status: str
    message: str
    updated_fields: list[str]


class OverlayDeleteResponse(CamelModel):
    """Response for DELETE /api/overlays/ endpoint."""

    status: str
