# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""External firmware-activity API route.

Read-only polled view of devices showing in-progress/drifted firmware that are
NOT managed by any non-terminal rollout. View-only awareness surface — no
control actions.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from src.api.authz.require import min_role
from src.api.dependencies import get_node_registry, get_rollout_coordinator
from src.core.auth.roles import Role
from src.core.firmware.use_cases.queries.get_external_fw_activity import (
    get_external_fw_activity,
)
from src.core.firmware.use_cases.schemas.firmware_activity_view_model import (
    ExternalFirmwareActivityResponse,
)
from src.infrastructure.response.envelope import ApiResponse, envelope
from src.infrastructure.store.dependencies import get_store

router = APIRouter()


@router.get(
    "/external-activity",
    response_model=ApiResponse[ExternalFirmwareActivityResponse],
    summary="Devices with in-progress firmware updates not managed by a rollout",
    dependencies=[min_role(Role.VIEWER)],
)
async def get_external_firmware_activity(
    node_registry: Any = Depends(get_node_registry),
    store: Any = Depends(get_store),
    coordinator: Any = Depends(get_rollout_coordinator),
) -> ApiResponse[ExternalFirmwareActivityResponse]:
    """Return external (non-rollout-managed) firmware activity across the fleet."""
    return envelope(get_external_fw_activity(node_registry=node_registry, store=store, coordinator=coordinator))
