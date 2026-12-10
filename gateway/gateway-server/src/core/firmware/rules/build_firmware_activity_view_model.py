# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pure builder for the external firmware-activity surface.

Given a device's ``node`` feature dict and identity, emit one
FirmwareActivityItem per image target showing in-progress (pct 1..99) or
drifted (set != cur, set is a real target) firmware. No I/O — pure function.
"""

from __future__ import annotations

from typing import Any

from src.core.firmware.rules.firmware_properties import get_firmware_properties
from src.core.firmware.rules.firmware_rules import version_matches
from src.core.firmware.rules.image_targets import IMAGE_TARGETS
from src.core.firmware.use_cases.schemas.firmware_activity_view_model import (
    FirmwareActivityItem,
)


def build_external_fw_activity(
    *,
    node_data: dict[str, Any] | None,
    node_id: str,
    device_name: str,
    mac_address: str,
    is_online: bool,
) -> list[FirmwareActivityItem]:
    """Return one item per processor showing in-progress/drifted firmware. [] if none."""
    fw = node_data or {}
    items: list[FirmwareActivityItem] = []

    for processor in IMAGE_TARGETS.ids():
        props = get_firmware_properties(processor)
        cur = fw.get(props.current)
        target = fw.get(props.target)
        pct = fw.get(props.progress)

        # A fed chip's sentinel: a current version of 0.0 means the node has not
        # heard from that chip yet, not drift.
        if IMAGE_TARGETS.applies_fed(processor) and cur == 0.0:
            continue

        # A negative goal is a multicast FOTA enrollment: the campaign service owns
        # that node's receive, and its progress lives on the Multicast tab.
        if isinstance(target, int | float) and target < 0:
            continue

        # bool is a subclass of int; exclude it explicitly.
        in_progress = isinstance(pct, int) and not isinstance(pct, bool) and 1 <= pct <= 99

        has_target = target not in (None, 0.0)
        drift = has_target and not version_matches(cur, target) and not in_progress

        if not (in_progress or drift):
            continue

        items.append(
            FirmwareActivityItem(
                node_id=node_id,
                device_name=device_name,
                mac_address=mac_address,
                is_online=is_online,
                processor=processor,
                current_version=cur,
                target_version=target,
                progress_percent=pct if in_progress else None,
                activity_kind="in_progress" if in_progress else "version_drift",
            )
        )

    return items
