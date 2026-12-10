# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# src/core/alarms/entities/alarm_events.py
"""Alarm event domain objects."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from src.core.shared.clock import now


@dataclass
class AlarmEvent:
    """Business-level alarm event with node context.

    This represents an alarm state change with node_id added by the business layer.
    The mesh layer returns simple dicts with node-level alarm data, and the business
    layer creates AlarmEvent objects by adding node context.

    Attributes:
        node_id: Identifier of the node (added by business layer)
        device_id: EUI-64 MAC of the device. Carried alongside node_id
                   rather than parsed back out of it: the two only coincide
                   because auto-commissioning formats ids as node-<mac>.
        alarm_id: Alarm slot number (0-63)
        is_active: True if alarm is active, False if RTN (return-to-normal)
        causality: What triggered the alarm ("threshold", "rate", "both", "unknown",
                   "sensor_error", "binary")
        event_type: Type of event ("alarm_active", "alarm_rtn")
        timestamp: When this event was created (auto-populated)
        temperatures: Optional array of the board's channel readings (None for a failed channel)
        feature_set: Source feature set (``node``, ``app``, or a pack's set);
                     keyword-only and required, so no alarm names a set by default
        message: Pre-formatted message (for alarms whose catalog entry words them)
    """

    node_id: str
    alarm_id: int
    is_active: bool
    device_id: str = ""
    causality: str = "unknown"
    event_type: str = "alarm_active"
    timestamp: Optional[datetime] = None
    temperatures: Optional[list[Optional[float]]] = None
    feature_set: str = field(kw_only=True)
    message: Optional[str] = None

    def __post_init__(self) -> None:
        """Auto-populate timestamp if not provided."""
        if self.timestamp is None:
            self.timestamp = now()
