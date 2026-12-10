# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Acknowledge specific alarms on a node."""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.core.alarms.use_cases.commands._helpers import _get_manager_or_404, _send_firmware_ack

if TYPE_CHECKING:
    from src.core.alarms.use_cases.alarm_manager import AlarmRegistry
    from src.core.alarms.use_cases.schemas.ack_responses import AcknowledgeAlarmResponse
    from src.core.devices.ports import MeshServicePort, StorePort


def acknowledge_alarm(
    alarm_registry: AlarmRegistry,
    mesh_service: MeshServicePort | None,
    store: StorePort | None,
    node_id: str,
    alarm_ids: list[str],
    user_id: str,
) -> AcknowledgeAlarmResponse:
    """Acknowledge specific alarms on a node."""
    from src.core.alarms.use_cases.schemas.ack_responses import AcknowledgeAlarmResponse

    mgr = _get_manager_or_404(alarm_registry, node_id)

    acknowledged_count = 0
    failed_ids: list[str] = []

    for alarm_uuid in alarm_ids:
        alarm = mgr.alarms_by_id.get(alarm_uuid)

        success = mgr.acknowledge_alarm_by_id(node_id, alarm_uuid, user_id)
        if success:
            acknowledged_count += 1
            if alarm:
                _send_firmware_ack(
                    mesh_service,
                    store,
                    node_id,
                    alarm.feature_set,
                    alarm.alarm_id,
                )
        else:
            failed_ids.append(alarm_uuid)

    return AcknowledgeAlarmResponse(
        status="success" if acknowledged_count > 0 else "failed",
        acknowledged_count=acknowledged_count,
        failed_ids=failed_ids,
    )
