# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Alarm acknowledgement and clear response models."""

from __future__ import annotations

from typing import Literal

from src.core.shared.schemas.camel_model import CamelModel

AckStatus = Literal["success", "failed"]
# Matches compute_node_status() return values in alarm_domain.py
NodeAlarmStatus = Literal["alarm", "rtn", "acknowledged", "normal"]


class NodeAlarmCountsBreakdown(CamelModel):
    """Per-node alarm count breakdown matching AlarmManager.get_alarm_counts().

    `total` is how many alarms the node has on record in the registry --
    the number the three buckets partition. `annunciated` is how many demand
    attention right now; it is the number a badge or status pill should read.
    The two diverge exactly when recovered alarms exist.
    """

    active_unacknowledged: int = 0
    active_acknowledged: int = 0
    rtn: int = 0
    total: int = 0
    annunciated: int = 0


class AcknowledgeAlarmResponse(CamelModel):
    """Response for POST /api/v1/nodes/{id}/acknowledge."""

    status: AckStatus
    acknowledged_count: int
    failed_ids: list[str]


class AcknowledgeAllAlarmsResponse(CamelModel):
    """Response for POST /api/v1/nodes/{id}/acknowledge-all."""

    acknowledged_count: int
    node_id: str
    new_status: NodeAlarmStatus
    alarm_counts: NodeAlarmCountsBreakdown


class ClearRtnAlarmsResponse(CamelModel):
    """Response for POST /api/v1/nodes/{id}/clear-rtn."""

    cleared_count: int
    node_id: str
    new_status: NodeAlarmStatus
    alarm_counts: NodeAlarmCountsBreakdown
