# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Delete firmware command — validates and removes a firmware version."""

from __future__ import annotations

import logging
from typing import Any

from src.core.firmware.exceptions.firmware_exceptions import (
    FirmwareDeleteRefusedError,
    FirmwareVersionInUseError,
    FirmwareVersionNotFoundError,
    FirmwareVersionRetainedError,
)
from src.core.firmware.rules.delete_rules import is_firmware_in_active_rollout, is_firmware_replaced_by_active_rollout
from src.core.firmware.rules.library_kinds import library_processors

log = logging.getLogger(__name__)


def delete_firmware_command(
    processor: str,
    version: str,
    firmware_provider: Any,
    rollout_coordinator: Any,
    username: str,
) -> None:
    """Validate and delete a firmware version.

    Raises pure domain exceptions (caller translates to HTTP):
        FirmwareVersionNotFoundError: processor not supported or firmware missing.
        FirmwareVersionInUseError: firmware is referenced by an active rollout.
        FirmwareVersionRetainedError: an active rollout replaced it, and its
            nodes may fetch it back (self-recovery).
        FirmwareDeleteRefusedError: provider refused the delete.
    """
    if processor not in library_processors():
        raise FirmwareVersionNotFoundError(processor, version)

    if not firmware_provider.has_firmware(processor, version):
        raise FirmwareVersionNotFoundError(processor, version)

    active_targets = rollout_coordinator.get_active_firmware_targets()
    if is_firmware_in_active_rollout(processor, version, active_targets):
        raise FirmwareVersionInUseError(processor, version)
    if is_firmware_replaced_by_active_rollout(processor, version, rollout_coordinator.get_active_replaced_versions()):
        raise FirmwareVersionRetainedError(processor, version)

    deleted = firmware_provider.delete_firmware(processor, version)
    if not deleted:
        raise FirmwareDeleteRefusedError(processor, version)

    log.info("Firmware deleted: processor=%s, version=%s (user=%s)", processor, version, username)
