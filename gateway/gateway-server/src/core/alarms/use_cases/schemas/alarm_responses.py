# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Alarm-related models for nodes feature."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import Field

from src.core.devices.enums import AlarmCausality, AlarmType
from src.core.devices.schemas.base import NodeLocation
from src.core.shared.schemas.camel_model import CamelModel


class AlarmBase(CamelModel):
    """Base alarm schema with core identification and metadata."""

    id: str
    alarm_id: int = Field(..., ge=0, le=63, description="Alarm ID (0-63)")
    node_id: str
    node_name: str
    mac_address: str = Field(
        default="",
        description=(
            "EUI-64 MAC of the device that raised the alarm. Carried explicitly "
            "rather than parsed back out of node_id: the two only coincide "
            "because auto-commissioning happens to format ids as "
            "node-<mac>, and a device named by hand has no such id."
        ),
    )
    type: AlarmType
    message: str
    timestamp: datetime
    acknowledged: bool = False


class AlarmDetail(AlarmBase):
    """Detailed alarm with sensor data and threshold metadata.

    A pack whose threshold source adds fields to an alarm's detail serves a
    subclass declaring them (the ``alarm_detail`` response model slot).
    """

    sensor_id: Optional[int] = Field(None, description="The sensor channel the alarm is measured on")
    sensor_value: Optional[float] = Field(None, description="The alarm's value now, in the threshold's unit")
    threshold: Optional[float] = Field(None, description="Trip threshold that was exceeded")
    threshold_unit: Optional[str] = Field(
        None,
        description=(
            "The unit the threshold, the return-to-normal threshold and the alarm's values are in "
            "(e.g. '°C', '%RH', 'V'), as the pack's threshold source gives it. Null when the source "
            "names none: the gateway assumes no unit."
        ),
    )
    location: NodeLocation
    duration: Optional[int] = Field(None, description="Duration in seconds")
    active: bool = Field(default=True, description="Computed: alarm is active (!returned_to_normal)")
    severity: Literal["critical", "warning", "info"] = Field(
        default="warning",
        description=(
            "The gateway's tier for the alarm: by its magnitude past the threshold for a "
            "threshold alarm, the tier its app's spec gave the bit for an app_alarm, "
            "otherwise by its type."
        ),
    )
    device_type: Optional[str] = Field(
        None,
        description=(
            "Role of the device the alarm belongs to, as the gateway classifies it. Lets a "
            "pushed alarm be filed into device-type filtered lists "
            "without a refetch. Null when the gateway has not classified the device yet."
        ),
    )

    # RTN and acknowledgment tracking
    rtn_at: Optional[datetime] = Field(None, description="When alarm returned to normal")
    acknowledged_at: Optional[datetime] = Field(None, description="When alarm was acknowledged")
    acknowledged_by: Optional[str] = Field(None, description="User who acknowledged alarm")

    # Rich structured data fields for enhanced UI
    sensor_name: Optional[str] = Field(None, description="Human-readable sensor name (e.g., 'Probe 1')")
    description: Optional[str] = Field(
        None,
        description="The alarm rule's threshold description (e.g., 'Air temperature high limit')",
    )
    threshold_rtn: Optional[float] = Field(None, description="Return-to-normal threshold")
    causality: Optional[AlarmCausality] = Field(
        None,
        description="What triggered the alarm: 'threshold', 'rate', 'both', or 'unknown'",
    )
    has_sensor_error: bool = Field(default=False, description="True if alarm caused by sensor error (NaN reading)")
    sensor_errors: list[int] = Field(
        default_factory=list,
        description="Array of sensor channel IDs returning NaN (unplugged/failed sensors)",
    )

    # Trip tracking fields
    trip_value: Optional[float] = Field(None, description="The alarm's value when it tripped")
    trip_at: Optional[datetime] = Field(
        None,
        description=(
            "Timestamp of the most recent trip. Equal to `timestamp` (the original "
            "first-trigger time) on the initial trip; updated on every re-trigger. "
            "Use `timestamp` for the original first-trigger time."
        ),
    )

    # Re-trigger tracking fields
    occurrence_count: int = Field(
        1,
        description="Number of times alarm has triggered (increments on re-trigger after RTN)",
    )
    previous_rtn_at: Optional[datetime] = Field(None, description="Timestamp of previous RTN before re-trigger")


class AlarmDetailFirmware(CamelModel):
    """Firmware alarm detail with alarm_id and causality (NOT raw bitmasks in v1)."""

    alarm_id: int = Field(..., ge=0, le=63, description="Alarm ID (0-63)")
    causality: str = Field(..., description="Alarm causality: threshold, rate, both, or sensor_error")
    started_at: datetime = Field(..., description="When alarm started")
    acknowledged: bool = Field(default=False, description="Whether alarm is acknowledged")
    acknowledged_at: Optional[datetime] = Field(None, description="When alarm was acknowledged")
    acknowledged_by: Optional[str] = Field(None, description="Who acknowledged the alarm")
    returned_to_normal: bool = Field(default=False, description="Whether alarm has RTN")
    has_sensor_error: bool = Field(default=False, description="True if alarm caused by sensor error (NaN reading)")


class AlarmHistoryResponse(CamelModel):
    """Response for GET /api/nodes/{id}/alarm-history endpoint.

    Returns paginated alarm history for a specific node.
    """

    alarms: list[AlarmDetail] = Field(description="List of alarm history events")
    total: int = Field(description="Total count of all alarm history events")
    has_more: bool = Field(description="True if more events exist beyond current page")


class AlarmStateResponse(CamelModel):
    """Response for GET /api/nodes/{id}/alarms endpoint."""

    alarms: list[AlarmDetailFirmware] = Field(description="List of active alarms")
    alarm_count: int = Field(description="Total number of active alarms")
    node_id: str = Field(description="Node ID")
