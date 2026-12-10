# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""AlarmState — domain entity for alarm lifecycle state.

Represents a single firmware-based alarm instance with its full lifecycle:
creation, acknowledgment, return-to-normal, and re-trigger tracking.
"""

import uuid
from collections.abc import Mapping
from datetime import datetime
from typing import Any, Optional

from src.core.shared.clock import now


class AlarmState:
    """Firmware-based alarm state using granular alarm_ids.

    This is the NEW alarm representation that uses composite key
    (node_id, alarm_id) instead of just sensor_id.

    Attributes:
        id: Unique UUID for this alarm instance
        node_id: Node identifier
        alarm_id: Alarm slot number (0-63)
        causality: What triggered alarm ("threshold", "rate", "both", "sensor_error")
        feature_set: Source feature set ("node", "app", or a pack's set)
        alarm_type: Classified alarm type ("high_temperature", "sensor_failure", etc.)
        message: Human-readable alarm message
        started_at: When alarm first triggered
        acknowledged: Whether alarm has been acknowledged
        acknowledged_at: When alarm was acknowledged
        acknowledged_by: User who acknowledged
        returned_to_normal: Whether alarm has returned to normal
        rtn_at: When alarm returned to normal
        occurrence_count: Number of times alarm has re-triggered
        previous_rtn_at: Last RTN timestamp before re-trigger
        sensor_channel: The sensor channel the alarm is measured on
        sensor_name: Human-readable sensor name from the alarm threshold source
        threshold_trip: Trip threshold value
        threshold_rtn: Return-to-normal threshold
        threshold_unit: The unit the thresholds and the alarm's values are in, as
            the pack's threshold source gives it; None when it names none
        current_value: Current sensor reading
        detail: Fields the pack's threshold source recorded on the alarm
            (``AlarmThresholdRules.alarm_record``), beside the core's; never
            a core field's name
        has_sensor_error: True if triggered by NaN sensor reading
        sensor_errors: List of channel IDs returning NaN
        trip_value: Value at trip time
        trip_at: When alarm tripped
        device_id: EUI-64 MAC of the device, carried from the poll that raised
            the alarm. Kept beside node_id rather than parsed out of it —
            the two only coincide for auto-commissioned node-<mac> ids.
    """

    def __init__(
        self,
        node_id: str,
        alarm_id: int,
        causality: str,
        device_id: str = "",
        *,
        feature_set: str,
        alarm_type: str = "high_temperature",
        message: str = "",
        started_at: Optional[datetime] = None,
        sensor_channel: Optional[int] = None,
        sensor_name: Optional[str] = None,
        threshold_trip: Optional[float] = None,
        threshold_rtn: Optional[float] = None,
        threshold_unit: Optional[str] = None,
        current_value: Optional[float] = None,
        detail: Optional[Mapping[str, Any]] = None,
        has_sensor_error: bool = False,
        sensor_errors: Optional[list[int]] = None,
    ):
        """Initialize alarm state instance.

        Args:
            node_id: Node identifier.
            alarm_id: Alarm slot number (0-63).
            causality: What triggered alarm (threshold/rate/both).
            feature_set: Source feature set ("node", "app", or a pack's set).
            alarm_type: Classified alarm type ("high_temperature", "sensor_failure", etc.).
            message: Human-readable alarm message.
            started_at: When alarm first triggered.
            sensor_channel: The sensor channel the alarm is measured on.
            sensor_name: Human-readable sensor name from the alarm threshold source.
            threshold_trip: Trip threshold value.
            threshold_rtn: Return-to-normal threshold.
            threshold_unit: The unit of the thresholds and the alarm's values, or None.
            current_value: Current sensor reading.
            detail: Fields the pack's threshold source recorded on the alarm.
            has_sensor_error: True if triggered by NaN reading.
            sensor_errors: List of channel IDs returning NaN.
        """
        self.id = str(uuid.uuid4())
        self.node_id = node_id
        self.device_id = device_id
        self.alarm_id = alarm_id
        self.causality = causality
        self.feature_set = feature_set
        self.alarm_type = alarm_type
        self.message = message
        self.started_at = started_at or now()
        self.acknowledged = False
        self.acknowledged_at: Optional[datetime] = None
        self.acknowledged_by: Optional[str] = None
        self.returned_to_normal = False
        self.rtn_at: Optional[datetime] = None

        # Re-trigger tracking
        self.occurrence_count = 1
        self.previous_rtn_at: Optional[datetime] = None

        # Structured data fields for rich frontend UX
        self.sensor_channel = sensor_channel
        self.sensor_name = sensor_name
        self.threshold_trip = threshold_trip
        self.threshold_rtn = threshold_rtn
        self.threshold_unit = threshold_unit
        self.current_value = current_value
        self.detail: dict[str, Any] = dict(detail or {})

        # Sensor error tracking
        self.has_sensor_error = has_sensor_error
        self.sensor_errors = sensor_errors or []

        # Trip tracking fields
        self.trip_value = current_value
        self.trip_at = self.started_at

    def acknowledge(self, user_id: Optional[str] = None) -> None:
        """Acknowledge this alarm.

        Args:
            user_id: User who acknowledged (optional)
        """
        self.acknowledged = True
        self.acknowledged_at = now()
        self.acknowledged_by = user_id

    def to_dict(self) -> dict[str, Any]:
        """Serialize alarm state to dictionary.

        Used by history archival and merged history views.
        Single source of truth for AlarmState -> dict mapping. The fields the
        pack recorded (``detail``) are in it beside the core's, which they
        never replace.
        """
        record = {
            "id": self.id,
            "node_id": self.node_id,
            "alarm_id": self.alarm_id,
            "causality": self.causality,
            "feature_set": self.feature_set,
            "alarm_type": self.alarm_type,
            "message": self.message,
            "started_at": self.started_at,
            "acknowledged": self.acknowledged,
            "acknowledged_at": self.acknowledged_at,
            "acknowledged_by": self.acknowledged_by,
            "returned_to_normal": self.returned_to_normal,
            "rtn_at": self.rtn_at,
            "occurrence_count": self.occurrence_count,
            "previous_rtn_at": self.previous_rtn_at,
            "sensor_channel": self.sensor_channel,
            "sensor_name": self.sensor_name,
            "threshold_trip": self.threshold_trip,
            "threshold_rtn": self.threshold_rtn,
            "threshold_unit": self.threshold_unit,
            "current_value": self.current_value,
            "trip_value": self.trip_value,
            "trip_at": self.trip_at,
            "has_sensor_error": self.has_sensor_error,
            "sensor_errors": self.sensor_errors,
        }
        for key, value in self.detail.items():
            record.setdefault(key, value)
        return record
