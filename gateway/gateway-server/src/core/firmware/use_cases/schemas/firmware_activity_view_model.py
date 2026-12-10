# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""View-model schemas for the external firmware-activity surface.

A device can be mid-firmware-update without any RolloutCoordinator rollout
managing it (CLI-triggered, started in another session, surviving a gateway
restart). These schemas describe such "external" activity for the read-only
GET /api/v1/firmware/external-activity endpoint.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from src.core.shared.schemas.camel_model import CamelModel


class FirmwareActivityItem(CamelModel):
    """One processor on one device showing in-progress / drifted firmware.

    A device updating two image targets yields two items.
    """

    node_id: str
    device_name: str
    mac_address: str
    is_online: bool
    processor: str  # an image target's id (GET /api/v1/firmware/targets)
    current_version: float | None = None  # the target's current-version property
    target_version: float | None = None  # its goal property (None/0.0 = no target set)
    progress_percent: int | None = None  # its progress property (only for in_progress)
    activity_kind: Literal["in_progress", "version_drift"]
    # in_progress  : progress in 1..99
    # version_drift: target set != current, and not in_progress


class ExternalFirmwareActivityResponse(CamelModel):
    """Devices with in-progress firmware updates not managed by a rollout."""

    items: list[FirmwareActivityItem]
    total: int
    generated_at: datetime
