# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Query: devices with in-progress/drifted firmware not managed by a rollout."""

from __future__ import annotations

from typing import Any

from src.core.devices.node_queries import get_all_configs
from src.core.firmware.rules.build_firmware_activity_view_model import (
    build_external_fw_activity,
)
from src.core.firmware.use_cases.schemas.firmware_activity_view_model import (
    ExternalFirmwareActivityResponse,
    FirmwareActivityItem,
)
from src.core.shared.clock import now
from src.mesh.features_desc import NODE_SET


def get_external_fw_activity(
    *,
    node_registry: Any,
    store: Any,
    coordinator: Any,
) -> ExternalFirmwareActivityResponse:
    """Scan all commissioned devices; emit firmware activity for the unmanaged ones."""
    managed = coordinator.get_active_node_ids()
    items: list[FirmwareActivityItem] = []

    for cfg in get_all_configs(store):
        if cfg.node_id in managed:
            continue
        node = node_registry.get(cfg.device_id)
        if node is None:
            continue
        items.extend(
            build_external_fw_activity(
                node_data=node.get_feature_data(NODE_SET),
                node_id=cfg.node_id,
                device_name=cfg.name or cfg.node_id,
                mac_address=node.device_id,
                is_online=node.is_online,
            )
        )

    items.sort(key=lambda i: (i.node_id, i.processor))
    return ExternalFirmwareActivityResponse(items=items, total=len(items), generated_at=now())
