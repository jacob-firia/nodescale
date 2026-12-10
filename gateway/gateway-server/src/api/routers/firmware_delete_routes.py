# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Firmware delete API routes."""

from typing import Any

from fastapi import APIRouter, Depends

from src.api.authz.require import require_role
from src.api.dependencies import get_firmware_provider, get_rollout_coordinator
from src.core.auth.roles import Role
from src.core.firmware.exceptions.firmware_exceptions import firmware_label
from src.core.firmware.use_cases.commands.delete_firmware import delete_firmware_command
from src.core.firmware.use_cases.schemas.firmware_responses import FirmwareDeleteResponse
from src.infrastructure.response.envelope import ApiResponse, envelope

router = APIRouter()


@router.delete(
    "/{processor}/{version}",
    response_model=ApiResponse[FirmwareDeleteResponse],
)
async def delete_firmware(
    processor: str,
    version: str,
    # First, so a refused caller never reaches the firmware services.
    _user: dict[str, Any] = Depends(require_role(Role.OPERATOR)),
    firmware_provider: Any = Depends(get_firmware_provider),
    rollout_coordinator: Any = Depends(get_rollout_coordinator),
) -> ApiResponse[FirmwareDeleteResponse]:
    """Delete a firmware version. Requires the operator role."""
    delete_firmware_command(
        processor, version, firmware_provider, rollout_coordinator, _user.get("username", "unknown")
    )
    return envelope(
        FirmwareDeleteResponse(
            processor=processor,
            version=version,
            message=f"Firmware {firmware_label(processor, version)} deleted successfully",
        )
    )
