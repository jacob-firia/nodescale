# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""NodeViewModelBase + its support types (leaf module).

This leaf holds the shared node base so that a pack's device view models can
import it (each composes the base) WITHOUT an import cycle: the base lives in a
module that imports no variant and no pack. The leaf imports only CamelModel and
other leaves (enums, primary_state_types) — no cycle.

DAG: node_view_model_base <- a pack's view models, and
node_view_model_base <- node_view_model_types.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, ClassVar, Literal

from pydantic import ConfigDict, Field, computed_field

from src.core.devices.enums import NodeStatusEnum
from src.core.devices.rules.primary_state_types import PrimaryStateTone
from src.core.shared.schemas.camel_model import CamelModel


class ChargePhase(str, Enum):
    """Battery charge state sourced from pwr feature set."""

    BULK = "bulk"
    ABSORPTION = "absorption"
    FLOAT = "float"
    DISCHARGING = "discharging"
    IDLE = "idle"


class FirmwareStatus(CamelModel):
    """Firmware versions for the node's main SoC and coprocessor."""

    main_cur: float | None = Field(None, description="Current main SoC firmware version.")
    main_set: float | None = Field(None, description="Desired main SoC firmware version.")
    main_pct: int | None = Field(None, description="Main SoC update progress (0-100).")
    coproc_cur: float | None = Field(None, description="Current coprocessor firmware version.")
    coproc_set: float | None = Field(None, description="Desired coprocessor firmware version.")
    coproc_pct: int | None = Field(None, description="Coprocessor update progress (0-100).")


class ExpectedDownChipData(CamelModel):
    """Data for the amber 'Rebooting…' / 'Updating…' chip.

    Rendered by the frontend when a gateway-initiated reboot or OTA
    install is in progress. The chip disappears when expectedDownState
    is null — which happens after deadline expiry or on rejoin.
    """

    label: Literal["Rebooting…", "Updating…"]
    cause: Literal["operator_reboot", "ota_install"]
    deadline_iso: datetime = Field(..., description="ISO 8601 UTC deadline timestamp.")
    elapsed_seconds: int = Field(..., description="Seconds since the reboot/OTA was triggered.")
    expected_total_seconds: int = Field(
        ...,
        description="Total expected window length in seconds (deadline - set_at).",
    )


class DriftAlarmEntry(CamelModel):
    """One property with detected or unrecoverable drift."""

    prop_key: str = Field(
        ...,
        description="Fully-qualified property key: '{feature_set}.{prop_name}'.",
    )
    # Concrete JSON-value union, NOT `Any`: an `Any` field serializes as an OpenAPI empty
    # schema whose zod codegen is `z.unknown()` — implicitly OPTIONAL in zod's inference,
    # while types.gen keeps the required key non-optional, so the FE zod and TS shapes
    # disagree and any fetch->view-model assignment fails to typecheck. A concrete
    # union renders as a required zod union, keeping the two in sync. Covers every property
    # value (scalar, array, or null) the property sync manager can hold.
    desired_value: bool | int | float | str | list[Any] | None = Field(
        ...,
        description="The gateway's desired value that the firmware isn't applying.",
    )
    last_reported_value: bool | int | float | str | list[Any] | None = Field(
        None,
        description="Most recently observed reported value (may be None if never polled).",
    )
    pending_since_iso: datetime = Field(
        ...,
        description="When this write was accepted and started waiting to be echoed.",
    )


class NodeViewModelBase(CamelModel):
    """Shared fields across all node kinds.

    Concrete variants extend this with a `kind` literal and a
    kind-specific embedded sub-shape, so the shared fields are defined exactly
    once.

    Frozen: the view-model cache serves a stored view model's JSON from bytes
    encoded once, so an in-place change would serve bytes that no longer match
    the object. A changed view model is a new object (build one, or
    ``model_copy(update=...)``), which the cache stores and encodes afresh.
    """

    model_config = ConfigDict(frozen=True)

    encodes_per_read: ClassVar[bool] = False
    """True when the JSON depends on the moment it is serialized, so encoded
    bytes must not be reused. Set by a variant that embeds such a field."""

    # --- Identity ---
    id: str = Field(..., description="Node identifier.")
    name: str = Field(..., description="Human-readable name.")
    mac_address: str = Field(..., description="EUI-64 MAC address.")

    # --- Connectivity ---
    is_online: bool = Field(..., description="True when NodeRegistry status == 'online'.")
    last_seen: datetime | None = Field(None, description="Last successful poll timestamp.")
    quality: Literal["good", "stale", "bad"] = Field(
        ...,
        description="Server-computed freshness tier: good | stale | bad. "
        "Derived at build time from the gateway clock so every client agrees.",
    )

    # --- Poll schedule ---
    # Contact freshness is judged on MISSED POLLS, not on a wall-clock age: a
    # site polling every 60 s is not stale at 45 s, and a site polling every 5 s
    # is very stale at 45 s. One threshold cannot serve both, so the miss count
    # and the cadence are published instead of a pre-baked "is it old" verdict.
    failed_polls: int = Field(0, description="Consecutive polls missed since the last response.")
    max_failed_polls: int = Field(3, description="Misses tolerated before the gateway calls the node offline.")
    next_poll_at: datetime | None = Field(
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
    poll_interval_sec: float | None = Field(
        None,
        description=(
            "Seconds between this node's polls as measured, not as configured; the value that produced nextPollAt."
        ),
    )
    mesh: Literal["subghz", "2p4ghz"] | None = Field(
        None,
        description=(
            "The radio whose mesh the node is on, subghz or 2p4ghz; null until the "
            "node has been polled since the gateway started."
        ),
    )

    # Was computed at serialization as now - last_seen, so a view model's JSON
    # changed on every read and could not be encoded once and served from bytes.
    # No screen reads it from a view model (quality carries the freshness tier,
    # lastSeen the age), but gateway-web's generated schema requires the key, and
    # a tab left open across a gateway upgrade keeps that schema. So the key
    # stays, always null, for one image release before it is removed. A pack's
    # own response block may carry a live value of its own and keep it.
    @computed_field  # type: ignore[prop-decorator]
    @property
    def seconds_since_last_heard(self) -> int | None:
        """Always null; read quality for freshness and lastSeen for the age. To be removed."""
        return None

    # --- Resolved status ---
    primary_state_label: str = Field(..., description="Precedence-resolved primary label.")
    primary_state_tone: PrimaryStateTone = Field(..., description="Semantic tone for the badge.")
    primary_state_reason: str | None = Field(None, description="Qualifier text.")
    primary_state_reason_short: str | None = Field(
        None,
        description=(
            "Compact qualifier for inline badges (e.g. 'Offline', 'Low battery'); full text stays in primaryStateReason."
        ),
    )
    node_status: NodeStatusEnum = Field(..., description="Canonical 5-state status.")

    # --- Mesh ---
    signal_strength: int | None = Field(None, description="Poll-success ratio percentage (0-100).")
    mesh_rssi: int | None = Field(None, description="Signal level of the node's link to its mesh parent (dBm).")
    rssi_percent: int | None = Field(None, description="Log-scale RSSI as 0-100 percentage.")

    # --- Power ---
    battery_soc: int | None = Field(None, description="Voltage-corrected state-of-charge (0-100).")
    battery_level: float | None = Field(None, description="Raw battery voltage in volts.")
    charge_phase: ChargePhase | None = Field(None, description="Battery charge state.")
    is_charging: bool | None = Field(None, description="Charger currently active.")
    low_batt_lockout: bool | None = Field(None, description="Low-battery lockout active.")

    # --- Position ---
    lat: float | None = Field(None, description="Site latitude.")
    lng: float | None = Field(None, description="Site longitude.")

    # --- Alarms rollup ---
    active_alarm_count: int = Field(0, description="Count of currently active alarms.")
    has_unacknowledged: bool = Field(False, description="Any active alarms remain unacknowledged.")

    # --- Service state ---
    # Tri-state on purpose: None means the firmware carries no commissioned flag
    # (every device on an image older than it), which is NOT the same as false.
    is_commissioned: bool | None = Field(
        None,
        description=(
            "The device's own reported commissioned flag. Null when the firmware "
            "carries no such flag -- not the same as false."
        ),
    )
    is_administratively_enabled: bool = Field(
        True,
        description=(
            "False when the operator has administratively disabled this device -- the "
            "out-of-service act its kind defines, the operator's own act. A state the "
            "device's firmware forced on its own does not clear this. "
            "Fleet tallies count only administratively enabled devices; rosters "
            "still list every device."
        ),
    )

    # --- Lifecycle ---
    is_identifying: bool = Field(False, description="LED identify-mode active.")
    is_detached: bool = Field(False, description="Detached-config mode.")
    has_app_set: bool = Field(
        False,
        description=(
            "The node reports the app feature set, so it runs applications. Gates the commands only that "
            "firmware understands."
        ),
    )

    # --- Expected-down (reboot/OTA intent tracking) ---
    expected_down_state: ExpectedDownChipData | None = Field(
        None,
        description=(
            "Populated during a gateway-initiated reboot or OTA install window. "
            "Null when the device is not in an expected-down state. "
            "The chip disappears at deadline expiry or on rejoin."
        ),
    )

    # --- Firmware ---
    firmware: FirmwareStatus = Field(..., description="Main SoC and coprocessor firmware status.")

    drift_alarms: list[DriftAlarmEntry] = Field(
        default_factory=list,
        description=(
            "One entry per property the device has not yet echoed back, with how "
            "long it has been waiting. Empty when everything written has landed."
        ),
    )
