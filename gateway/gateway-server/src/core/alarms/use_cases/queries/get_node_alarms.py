# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Get active alarms for a node query."""

from __future__ import annotations

from typing import Any

from src.core.alarms.use_cases.schemas.alarm_responses import AlarmDetailFirmware, AlarmStateResponse


def get_node_alarms(node_id: str, alarm_registry: Any) -> AlarmStateResponse:
    """Build an AlarmStateResponse from the alarm registry for a node.

    Args:
        node_id: Node identifier to query alarms for.
        alarm_registry: AlarmRegistry instance keyed by node_id.

    Returns:
        AlarmStateResponse with active alarm details and count.
    """
    alarm_details = []
    mgr = alarm_registry.get(node_id)
    if mgr:
        for (wp_id, _feature_set, _alarm_id), alarm_state in mgr.active_alarms.items():
            if wp_id == node_id:
                alarm_details.append(
                    AlarmDetailFirmware(
                        alarm_id=alarm_state.alarm_id,
                        causality=alarm_state.causality,
                        started_at=alarm_state.started_at,
                        acknowledged=alarm_state.acknowledged,
                        acknowledged_at=alarm_state.acknowledged_at,
                        acknowledged_by=alarm_state.acknowledged_by,
                        returned_to_normal=alarm_state.returned_to_normal,
                        has_sensor_error=alarm_state.has_sensor_error,
                    )
                )
    return AlarmStateResponse(alarms=alarm_details, alarm_count=len(alarm_details), node_id=node_id)
