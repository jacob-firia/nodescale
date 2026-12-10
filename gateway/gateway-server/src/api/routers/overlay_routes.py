# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Overlay API endpoints."""

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile

from src.api.authz.require import min_role
from src.api.dependencies import get_overlay_service
from src.api.schemas.overlays.overlay_schemas import (
    OverlayCreateResponse,
    OverlayDeleteResponse,
    OverlayListResponse,
    OverlayStatus,
    OverlayUpdateRequest,
    OverlayUpdateResponse,
)
from src.core.auth.roles import Role
from src.core.overlays.exceptions import OverlayNotFoundError
from src.core.overlays.rules import generate_overlay_url
from src.core.overlays.use_cases.services.overlay_service import OverlayService
from src.core.shared.clock import now
from src.infrastructure.response.envelope import ApiResponse, envelope

router = APIRouter(prefix="/api/v1/overlays", tags=["Overlays"])


@router.post("", response_model=ApiResponse[OverlayCreateResponse], dependencies=[min_role(Role.OPERATOR)])
async def upload_overlay(
    file: UploadFile = File(...),
    opacity: float = Form(1.0),
    rotation: float = Form(0),
    position_x1: float = Form(...),
    position_y1: float = Form(...),
    position_x2: float = Form(...),
    position_y2: float = Form(...),
    service: OverlayService = Depends(get_overlay_service),
) -> ApiResponse[OverlayCreateResponse]:
    """Upload new overlay image."""
    file_content = await file.read()

    overlay = service.create_overlay(
        file_content=file_content,
        filename=file.filename or "upload",
        opacity=opacity,
        rotation=rotation,
        position_x1=position_x1,
        position_y1=position_y1,
        position_x2=position_x2,
        position_y2=position_y2,
    )

    return envelope(
        OverlayCreateResponse(
            id=str(overlay.id),
            url=generate_overlay_url(overlay.id),
            status="success",
            message=f"Overlay {file.filename} uploaded successfully",
        )
    )


@router.get("/image", response_class=Response, dependencies=[min_role(Role.VIEWER)])
async def get_overlay_image(
    service: OverlayService = Depends(get_overlay_service),
) -> Response:
    """Serve the current overlay image bytes.

    The frontend reaches this through the URL from GET /api/v1/overlays,
    which carries the overlay id as a cache-buster — so the response can be
    cached hard: a replaced image always arrives under a new URL.
    """
    overlay = service.get_overlay()
    if not overlay:
        raise OverlayNotFoundError()

    return Response(
        content=overlay.image,
        media_type=overlay.content_type,
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )


@router.get("", response_model=ApiResponse[OverlayListResponse], dependencies=[min_role(Role.VIEWER)])
async def get_overlays(
    service: OverlayService = Depends(get_overlay_service),
) -> ApiResponse[OverlayListResponse]:
    """Get current overlay."""
    overlay = service.get_overlay()

    overlays = []
    if overlay:
        overlays.append(
            OverlayStatus(
                id=str(overlay.id),
                name=overlay.filename,
                url=generate_overlay_url(overlay.id),
                active=True,
                last_updated=overlay.created_at or now(),
                nodes_affected=0,
                health="healthy",
                bounds={
                    "x1": overlay.position_x1 or 0.0,
                    "y1": overlay.position_y1 or 0.0,
                    "x2": overlay.position_x2 or 0.0,
                    "y2": overlay.position_y2 or 0.0,
                },
                opacity=overlay.opacity,
                rotation=overlay.rotation,
            )
        )

    return envelope(OverlayListResponse(overlays=overlays, total_count=len(overlays)))


@router.patch("", response_model=ApiResponse[OverlayUpdateResponse], dependencies=[min_role(Role.OPERATOR)])
async def update_overlay(
    body: OverlayUpdateRequest, service: OverlayService = Depends(get_overlay_service)
) -> ApiResponse[OverlayUpdateResponse]:
    """Update overlay parameters (opacity, rotation, bounds)."""
    opacity = body.parameters.get("opacity") if body.parameters else None
    rotation = body.parameters.get("rotation") if body.parameters else None
    bounds = body.parameters.get("bounds") if body.parameters else None

    _, updated_fields = service.update_overlay(
        opacity=opacity,
        rotation=rotation,
        bounds=bounds,
    )

    return envelope(
        OverlayUpdateResponse(
            status="success",
            message="Overlay updated successfully",
            updated_fields=updated_fields,
        )
    )


@router.delete("", response_model=ApiResponse[OverlayDeleteResponse], dependencies=[min_role(Role.OPERATOR)])
async def delete_overlay(
    service: OverlayService = Depends(get_overlay_service),
) -> ApiResponse[OverlayDeleteResponse]:
    """Delete current overlay and its file."""
    service.delete_overlay()
    return envelope(OverlayDeleteResponse(status="deleted"))
