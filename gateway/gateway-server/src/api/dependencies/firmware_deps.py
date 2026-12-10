# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""FastAPI dependencies for firmware feature."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import Depends, Request

from src.api.dependencies._resolver import _resolve_from_state
from src.infrastructure.database import get_db
from src.infrastructure.persistence.repositories.firmware_rollout_repository import (
    FirmwareRolloutRepository,
)

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


def get_firmware_provider(request: Request) -> Any:
    """Get FirmwareProvider from app.state.

    Raises:
        ApiError: If provider not available.
    """
    return _resolve_from_state(request, "firmware_provider", object)


async def get_rollout_coordinator(request: Request) -> Any:
    """Get RolloutCoordinator from app.state.

    Raises:
        ApiError: If coordinator not available.
    """
    return _resolve_from_state(request, "rollout_coordinator", object)


def get_rollout_membership(db: Session = Depends(get_db)) -> FirmwareRolloutRepository:
    """Return a FirmwareRolloutRepository suitable for the RolloutMembershipPort."""
    return FirmwareRolloutRepository(db=db)


async def get_mfota_service(request: Request) -> Any:
    """Get the multicast FOTA campaign service from app.state."""
    return _resolve_from_state(request, "mfota_service", object)


async def mfota_service_if_any(request: Request) -> Any:
    """The multicast campaign service, or None on a gateway that runs none; never refuses the request."""
    return getattr(request.app.state, "mfota_service", None)


async def get_mfota_update_service(request: Request) -> Any:
    """Get the multicast update service from app.state."""
    return _resolve_from_state(request, "mfota_update_service", object)
