# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Base models shared across node schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import Field

from src.core.devices.enums import AlarmType
from src.core.shared.schemas.camel_model import CamelModel


class TemperatureSensor(CamelModel):
    """Temperature sensor reading with alarm status."""

    id: int
    value: Optional[float]
    unit: str = "°C"
    name: Optional[str] = None
    alarming: bool = False
    causality: Optional[str] = Field(
        None,
        description="Alarm causality: 'threshold', 'rate', 'both', or None if not alarming",
    )
    alarm_state: Optional[str] = Field(
        None,
        description="Alarm state: 'active', 'rtn', 'acknowledged', or None if not alarming",
    )


class NodeLocation(CamelModel):
    """Physical location metadata for node."""

    building: Optional[str] = None
    floor: Optional[str] = None
    room: Optional[str] = None
    zone: Optional[str] = None


class PowerStatus(CamelModel):
    """A device's battery and its power input, as every device with a battery reports them.

    The core's generic reading of the ``pwr`` set. A product whose devices
    report more (how they charge, why charging stops) serves its own model
    here (``PackRegistration.response_models["power_status"]``) and fills it
    (``PackRegistration.power_status_fields``).
    """

    # Input measurements
    v_in: Optional[float] = Field(None, description="Input voltage (V)")
    i_in: Optional[float] = Field(None, description="Input current (A)")

    # Battery measurements
    v_bat: Optional[float] = Field(None, description="Battery voltage (V)")
    i_bat: Optional[float] = Field(None, description="Battery current (A), positive=charging")
    tmp_bat: Optional[float] = Field(None, description="Battery temperature (°C)")
    bat_soc: Optional[int] = Field(None, description="Battery state of charge (0-100%)")

    # Computed
    input_power_watts: Optional[float] = Field(None, description="Input power (W)")
    battery_power_watts: Optional[float] = Field(None, description="Battery power (W)")


class NodeLiveStatus(CamelModel):
    """Real-time operational status of node."""

    online: bool
    last_seen: Optional[datetime] = None
    # Poll schedule. Contact freshness is judged on missed polls
    # rather than a wall-clock age, so a site polling every 60 s is not
    # reported as stale at 45 s while a site polling every 5 s still is.
    failed_polls: int = Field(0, description="Consecutive polls missed since the last response")
    max_failed_polls: int = Field(3, description="Misses tolerated before the gateway calls the node offline")
    next_poll_at: Optional[datetime] = Field(
        None,
        description=(
            "When this node is next due to be polled: the sweep's last visit to "
            "this node plus the measured period between recent poll cycles. "
            "Measured rather than configured, because the loop sleeps the "
            "configured interval and then walks the fleet, so a node is "
            "revisited every interval plus sweep duration. An out-of-band poll "
            "(dispatched immediately after a user property write) is extra "
            "contact and does not move this. Status-aware: an offline node is "
            "skipped by sweeps and reports its slower offline-retry window."
        ),
    )
    poll_interval_sec: Optional[float] = Field(
        None,
        description=(
            "Seconds between this node's polls as measured, not as configured; the value that produced nextPollAt"
        ),
    )
    signal_strength: Optional[int] = Field(None, ge=0, le=100, description="Mesh poll success rate percentage (0-100%)")
    mesh_rssi: Optional[int] = Field(None, description="Signal level of the node's link to its mesh parent (dBm)")
    rssi_percent: Optional[int] = Field(
        None, ge=0, le=100, description="Computed RSSI signal quality percentage (10-100%)"
    )
    battery_level: Optional[float] = Field(None, ge=0, le=60, description="Battery voltage (V)")
    battery_soc: Optional[int] = Field(None, ge=0, le=100, description="Battery state-of-charge percentage")
    uptime: Optional[float] = Field(None, description="Device uptime in seconds")
    pcb_temperature: Optional[float] = Field(None, description="PCB temperature in °C")
    power: Optional[PowerStatus] = Field(None, description="Extended power management status")
    utc_sync: Optional[bool] = Field(None, description="Device time synced to UTC")
    elevation: Optional[int] = Field(None, description="Device elevation in mm")


class NodeAlarm(CamelModel):
    """Alarm event associated with node."""

    id: str
    type: AlarmType
    message: str
    timestamp: datetime
    acknowledged: bool = False
    sensor_id: Optional[int] = None
    value: Optional[float] = None
    active: bool = Field(default=True, description="Computed: alarm is active (!returned_to_normal)")
    rule_id: Optional[int] = Field(
        default=None,
        description=(
            "The alarm profile rule (its alarm id) this alarm is for; null for an alarm "
            "that is not a temperature rule's. A rule on 2 sensors alarms both, so the sensor list "
            "cannot say which rule alarms."
        ),
    )
    causality: Optional[str] = Field(
        default=None,
        description="What set a temperature rule off: 'threshold', 'rate', 'both' or 'sensor_error'",
    )


class AlarmCounts(CamelModel):
    """Alarm count breakdown by state.

    `total` is everything the node has on record in the registry;
    `annunciated` is what demands attention right now (the annunciation
    rule). Every field the core breakdown carries must exist here too:
    Pydantic drops unknown keys silently, so a missing field is not an
    error, it is a count that quietly never reaches the frontend.
    """

    active_unacknowledged: int
    active_acknowledged: int
    rtn: int
    total: int
    annunciated: int
