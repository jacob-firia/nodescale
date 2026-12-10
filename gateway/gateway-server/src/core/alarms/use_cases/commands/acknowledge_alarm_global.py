# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Search all managers for an alarm UUID and acknowledge it."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from src.core.alarms.use_cases.commands._helpers import _send_firmware_ack

if TYPE_CHECKING:
    from src.core.alarms.use_cases.alarm_manager import AlarmRegistry
    from src.core.devices.ports import MeshServicePort, StorePort

log = logging.getLogger(__name__)


def acknowledge_alarm_global(
    alarm_registry: AlarmRegistry,
    mesh_service: MeshServicePort | None,
    store: StorePort | None,
    alarm_id: str,
    user_id: str,
) -> bool:
    """Search all managers for an alarm UUID and acknowledge it."""
    for wp_id, mgr in alarm_registry.all_managers().items():
        if alarm_id not in mgr.alarms_by_id:
            continue

        alarm = mgr.alarms_by_id.get(alarm_id)

        if mgr.acknowledge_alarm_by_id(wp_id, alarm_id, user_id):
            log.info("Acknowledged alarm %s in node %s by user %s", alarm_id, wp_id, user_id)
            if alarm:
                _send_firmware_ack(
                    mesh_service,
                    store,
                    wp_id,
                    alarm.feature_set,
                    alarm.alarm_id,
                )
            return True

    raise ValueError(f"Alarm not found: {alarm_id}")
