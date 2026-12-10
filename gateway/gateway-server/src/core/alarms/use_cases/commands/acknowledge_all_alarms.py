# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Acknowledge every RTN alarm on a node."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from src.core.alarms.use_cases.alarm_domain import compute_node_status
from src.core.alarms.use_cases.commands._helpers import _get_manager_or_404, _send_firmware_ack

if TYPE_CHECKING:
    from src.core.alarms.use_cases.alarm_manager import AlarmRegistry
    from src.core.alarms.use_cases.schemas.ack_responses import AcknowledgeAllAlarmsResponse
    from src.core.devices.ports import MeshServicePort, StorePort

log = logging.getLogger(__name__)


def acknowledge_all_alarms(
    alarm_registry: AlarmRegistry,
    mesh_service: MeshServicePort | None,
    store: StorePort | None,
    node_id: str,
    user_id: str,
) -> AcknowledgeAllAlarmsResponse:
    """Acknowledge every RTN alarm on a node."""
    from src.core.alarms.use_cases.schemas.ack_responses import (
        AcknowledgeAllAlarmsResponse,
        NodeAlarmCountsBreakdown,
    )

    mgr = _get_manager_or_404(alarm_registry, node_id)

    log.info("Acknowledging all alarms for node %s, user %s", node_id, user_id)

    rtn_alarms_snapshot = [
        alarm for alarm in mgr.active_alarms.values() if alarm.returned_to_normal and not alarm.acknowledged
    ]

    count = mgr.acknowledge_all_alarms(user_id)

    for alarm in rtn_alarms_snapshot:
        _send_firmware_ack(
            mesh_service,
            store,
            node_id,
            alarm.feature_set,
            alarm.alarm_id,
        )

    raw_counts = mgr.get_alarm_counts(node_id)
    new_status = compute_node_status(raw_counts)

    return AcknowledgeAllAlarmsResponse(
        acknowledged_count=count,
        node_id=node_id,
        new_status=new_status,
        alarm_counts=NodeAlarmCountsBreakdown(
            active_unacknowledged=raw_counts.get("active_unacknowledged", 0),
            active_acknowledged=raw_counts.get("active_acknowledged", 0),
            rtn=raw_counts.get("rtn", 0),
            total=raw_counts.get("total", 0),
            annunciated=raw_counts.get("annunciated", 0),
        ),
    )
