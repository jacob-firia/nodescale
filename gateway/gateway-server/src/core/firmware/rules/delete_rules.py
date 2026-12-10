# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pure rules for firmware deletion safety checks."""

from src.core.firmware.rules.firmware_rules import version_matches


def is_firmware_in_active_rollout(
    processor: str,
    version: str,
    active_firmware_targets: list[dict[str, str]],
) -> bool:
    """Check if a firmware version is referenced by any active rollout.

    Args:
        processor: Processor type (e.g., "main")
        version: Firmware version string (e.g., "1.0")
        active_firmware_targets: List of firmware_targets dicts from active rollouts.
            Each dict maps processor -> target version.

    Returns:
        True if any active rollout targets this exact (processor, version).
    """
    return any(targets.get(processor) == version for targets in active_firmware_targets)


def is_firmware_replaced_by_active_rollout(
    processor: str,
    version: str,
    replaced: list[tuple[str, str]],
) -> bool:
    """Check if an open rollout replaced this firmware on any of its nodes.

    A node whose new core never confirms fetches the core it replaced back from
    the gateway and reinstalls it, so that image must stay while the rollout is
    open.

    Args:
        processor: Processor type (e.g., "main")
        version: Firmware version string (e.g., "1.0")
        replaced: (processor, version) pairs the open rollouts' nodes ran when
            each rollout began.
    """
    for proc, from_version in replaced:
        if proc != processor:
            continue
        try:
            if version_matches(float(from_version), float(version)):
                return True
        except (TypeError, ValueError):
            if from_version == version:
                return True
    return False
