# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Node entity models."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import ConfigDict, Field, computed_field

from src.core.devices.enums import NodeStatusEnum, SyncStatusEnum
from src.core.devices.rules.device_classification import kind_from_roles
from src.core.devices.schemas.device_note_schemas import DeviceNote
from src.core.shared.schemas.camel_model import CamelModel

from .base import (
    NodeAlarm,
    NodeLiveStatus,
    NodeLocation,
    TemperatureSensor,
)


class NodeBase(CamelModel):
    """Base node schema with core identification fields."""

    id: str
    name: str
    mac_address: str
    ip_address: Optional[str] = Field(None, description="IPv6 address of the node")
    poll_count: Optional[int] = Field(None, description="Total number of poll attempts to this node")
    response_count: Optional[int] = Field(None, description="Number of successful responses from this node")
    registration_time: Optional[datetime] = Field(
        None, description="When the node was first registered with the gateway"
    )
    registrations_received: Optional[int] = Field(
        None,
        description=(
            "Registrations the gateway has received from this node, repeats included, counted since the "
            "gateway process started tracking it and as of the node's last poll attempt."
        ),
    )
    registrations_repeated: Optional[int] = Field(
        None,
        description=(
            "Registrations dropped as repeats: the node registered again with no answer from it since the one "
            "before. Climbing while responseCount stands still means the gateway hears the node but cannot reach it."
        ),
    )
    last_registration_at: Optional[datetime] = Field(None, description="When the latest registration arrived")
    location: NodeLocation
    status: NodeLiveStatus
    lat: Optional[float] = None
    lng: Optional[float] = None
    do_id: Optional[bool] = Field(None, description="True if node is in identification mode (flashing LEDs)")
    is_tag_node: bool = Field(
        default=False,
        description="Device has BLE asset tag capability (tagctl feature set)",
    )
    roles: dict[str, bool] = Field(
        default_factory=dict,
        description=(
            "Every capability role this device carries, keyed by role name. The map is "
            "open: a gateway reports only the roles its own product's devices can hold, "
            "so ignore any you do not use. Several roles may hold at once, and all are "
            "reported here. `kind` answers a different question (which ONE kind the "
            "device is), so for a device with several roles the two deliberately "
            "disagree."
        ),
    )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def kind(self) -> str:
        """The device's kind, one word for display and filtering, chosen from
        `roles` in the order the product's packs give their kinds. A kind is not
        a role name. One label for a device that may carry several roles; read
        `roles` when the full set matters.

        The set of kinds is open: ignore a kind you do not use.
        """
        return kind_from_roles(self.roles)


class NodeSummaryFlat(CamelModel):
    """Flattened node summary for efficient list responses (82% size reduction).

    This schema completely flattens all nested objects to minimize response size.
    All fields are top-level for maximum efficiency.

    Size optimization: Uses exclude_unset=True on serialization to omit None values,
    achieving 80%+ size reduction vs nested structure.
    """

    # Core identification
    id: str
    name: str
    mac_address: str
    ip_address: Optional[str] = Field(None, description="IPv6 address of the node")
    poll_count: Optional[int] = Field(None, description="Total poll attempts")
    response_count: Optional[int] = Field(None, description="Successful responses")
    registration_time: Optional[datetime] = Field(None, description="First registered timestamp")

    # Flattened location (optional fields)
    building: Optional[str] = None
    floor: Optional[str] = None
    room: Optional[str] = None
    zone: Optional[str] = None

    # Flattened status (only essential fields)
    online: bool
    last_seen: Optional[datetime] = Field(None, description="Last seen timestamp")
    signal_strength: Optional[int] = Field(
        None,
        ge=0,
        le=100,
        description="Mesh poll success rate percentage (0-100%)",
    )
    rssi_percent: Optional[int] = Field(
        None,
        ge=0,
        le=100,
        description=(
            "Computed RSSI signal quality percentage (10-100%) — derived from meshRssi via log-scale conversion."
        ),
    )
    battery_level: Optional[float] = Field(None, ge=0, le=60, description="Battery voltage (V)")
    battery_soc: Optional[int] = Field(None, ge=0, le=100, description="Battery state-of-charge percentage")
    uptime: Optional[float] = Field(None, description="Device uptime in seconds")

    # Position
    lat: Optional[float] = None
    lng: Optional[float] = None
    do_id: Optional[bool] = Field(None, description="Identification mode active")
    is_tag_node: bool = Field(
        default=False,
        description="Device has BLE asset tag capability (tagctl feature set)",
    )
    roles: dict[str, bool] = Field(
        default_factory=dict,
        description=(
            "Every capability role this device carries, keyed by role name. The map is "
            "open: a gateway reports only the roles its own product's devices can hold, "
            "so ignore any you do not use. Several roles may hold at once, and all are "
            "reported here. `kind` answers a different question (which ONE kind the "
            "device is), so for a device with several roles the two deliberately "
            "disagree."
        ),
    )
    tag_scan_enabled: Optional[bool] = Field(
        default=None,
        description=(
            "Reported tagctl.scan_en state. Only populated for tag-capable "
            "devices (is_tag_node); None when the device has not reported it."
        ),
    )
    coproc_ant: Optional[int] = Field(
        default=None,
        description=(
            "Reported node.coprocAnt, the coprocessor's antenna selection: 0=external, "
            "1=internal. None when the device has not reported it."
        ),
    )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def kind(self) -> str:
        """The device's kind, one word for display and filtering, chosen from
        `roles` in the order the product's packs give their kinds. A kind is not
        a role name. One label for a device that may carry several roles; read
        `roles` when the full set matters.

        The set of kinds is open: ignore a kind you do not use.
        """
        return kind_from_roles(self.roles)

    # Temperature aggregations (primary_temp can be None for NaN handling)
    primary_temp: Optional[float] = Field(None, description="Primary temperature sensor value")
    temp_sensor_count: int = Field(0, description="Total number of temperature sensors")
    alarming_sensor_ids: list[int] = Field(default_factory=list, description="IDs of sensors currently alarming")

    sync_summary: Optional[SyncStatusEnum] = Field(
        default=None,
        description=(
            "The most salient unconverged property sync status on this device, "
            "or None when every tracked property is confirmed. Lets the site "
            "list show one chip per row instead of making the operator open "
            "each device to find out whether a write landed. Salience order: "
            "error, offline, sent, pending."
        ),
    )

    sync_summary_is_persistent: Optional[bool] = Field(
        default=None,
        description=(
            "Whether the property behind sync_summary persists (RW_NV). The "
            "same status means different things either way — a persistent "
            "value is re-sent on every poll until the device echoes it, while "
            "a one-shot command goes out once and is failed if that poll "
            "misses — so the frontend picks its wording from this. None "
            "whenever sync_summary is None."
        ),
    )

    # Alarm aggregations
    active_alarm_count: int = Field(0, description="Number of active alarms")
    has_unacknowledged: bool = Field(False, description="True if any alarms are unacknowledged")
    node_status: NodeStatusEnum = Field(
        ..., description="Node status: alarm, rtn, acknowledged, normal, offline"
    )
    fw_main_cur: Optional[float] = Field(None, description="The node set's fwMainCur (main SoC current version)")
    fw_coproc_cur: Optional[float] = Field(None, description="The node set's fwCoprocCur (coprocessor current version)")
    firmware_versions: dict[str, Optional[float]] = Field(
        default_factory=dict,
        description=(
            "Each image target's running version, by the target's id "
            "(GET /api/v1/firmware/targets); None for one the node has not reported."
        ),
    )
    app_cur: Optional[str] = Field(
        None,
        description=(
            "The application bundle the node runs, `<app>@<version>` (`app.cur`). None when "
            "the node has no `app` feature set; an empty string when it has the set and no "
            "application installed."
        ),
    )
    feature_sets: list[str] = Field(
        default_factory=list,
        description=(
            "The feature sets the node has reported, by name, sorted. Empty until it has "
            "been read. What a node can be sent follows from it: an application bundle "
            "needs `app`."
        ),
    )
    mesh: Optional[str] = Field(
        None,
        description="The radio whose mesh the node was last polled on, subghz or 2p4ghz; None until polled.",
    )
    is_commissioned: Optional[bool] = Field(
        None,
        description=(
            "Whether the device reports itself commissioned. None means the "
            "firmware carries no such flag, which is not the same as False."
        ),
    )
    is_detached: bool = Field(
        default=False,
        description="Detached config mode — gateway skips property sync enforcement",
    )
    in_service: bool = Field(
        default=True,
        description=(
            "Whether the site is relying on this device (operational_rules). False only "
            "for a device the operator took out of service. Fleet counts and alarm "
            "counts leave such a device out; lists and the map still show it."
        ),
    )
    commissioned_at: Optional[datetime] = Field(None, description="When node was commissioned")
    commissioned_by: Optional[str] = Field(None, description="User who commissioned the node")

    model_config = ConfigDict(from_attributes=True)


class NodeDetail(NodeBase):
    """Detailed node information with sensors and alarms."""

    is_detached: bool = Field(
        default=False,
        description="Detached config mode — gateway skips property sync enforcement",
    )
    # Whether a device is commissioned now, beside *when* it was, tells a
    # decommissioned device from one never commissioned. Both fields follow the
    # is_detached precedent above: administrative state, summary and detail.
    #
    # Nullable because the answer is the device's own reported flag: firmware
    # without the flag reports nothing, and there is no honest boolean for that.
    is_commissioned: Optional[bool] = Field(
        None,
        description=(
            "Whether the device reports itself commissioned. None means the "
            "firmware carries no such flag, which is not the same as False."
        ),
    )
    commissioned_by: Optional[str] = Field(None, description="User who last put the node into service")
    temperature_sensors: list[TemperatureSensor]
    alarms: list[NodeAlarm] = Field(default_factory=list)
    node_status: NodeStatusEnum = Field(
        ..., description="Node status: alarm, rtn, acknowledged, normal, offline"
    )
    commissioning_date: Optional[datetime] = None
    firmware_version: Optional[str] = None
    model: Optional[str] = None
    temperature_trends: Optional[dict[int, list[float]]] = Field(
        None, description="Historical temperature data per sensor ID"
    )
    door_status: Optional[str] = Field(None, description="Open or Closed")
    alarm_history: Optional[list[dict[str, Any]]] = Field(None, description="Historical alarm events for this node")
    # Firmware version properties - main SoC
    fw_main_cur: Optional[float] = Field(None, description="Main SoC current firmware version (e.g., 1.0)")
    fw_main_set: Optional[float] = Field(None, description="Main SoC target firmware version for update")
    fw_main_pct: Optional[int] = Field(None, ge=0, le=100, description="Main SoC firmware update progress (0-100%)")
    # Firmware version properties - coprocessor
    fw_coproc_cur: Optional[float] = Field(None, description="Coprocessor current firmware version (e.g., 2.0)")
    fw_coproc_set: Optional[float] = Field(None, description="Coprocessor target firmware version for update")
    fw_coproc_pct: Optional[int] = Field(
        None, ge=0, le=100, description="Coprocessor firmware update progress (0-100%)"
    )
    firmware_versions: dict[str, Optional[float]] = Field(
        default_factory=dict,
        description=(
            "Each image target's running version, by the target's id "
            "(GET /api/v1/firmware/targets); None for one the node has not reported."
        ),
    )
    # Firmware update timestamps
    fw_main_updated: Optional[datetime] = Field(None, description="When main SoC firmware was last updated via OTA")
    fw_coproc_updated: Optional[datetime] = Field(
        None, description="When coprocessor firmware was last updated via OTA"
    )
    # Operator notes. Carried on the detail payload so anything that
    # already reads a device — an agent or a support tool — sees the
    # notes without knowing a second endpoint exists. The Config card
    # still reads /notes directly, because it has to refetch after every add
    # and delete and does not want the whole device back each time.
    notes: list[DeviceNote] = Field(
        default_factory=list,
        description="This device's operator notes, newest first, capped at the visible cap",
    )
