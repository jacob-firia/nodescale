# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""NodeEntity — frozen value object for the node feature set.

Wraps the raw camelCase firmware dict and exposes snake_case attributes
with computed properties for firmware update status, location, alarms,
and identify mode.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Optional

# ---------------------------------------------------------------------------
# RSSI-to-percent conversion (WiSUN 915 MHz)
# ---------------------------------------------------------------------------

_RSSI_MAX = -10  # dBm — strongest expected signal
_RSSI_MIN = -95  # dBm — weakest usable signal
_PCT_MAX = 100
_PCT_MIN = 10

NO_READING_RSSI = -255
"""``node.meshRssi``'s firmware init value (``features_desc.py``).

It means *this node has never reported a signal* — not *the signal is
extraordinarily weak*. Every read path must pass raw meshRssi through
:func:`normalize_rssi` before interpreting it.
"""


def normalize_rssi(rssi: int | None) -> int | None:
    """Turn the firmware's no-reading sentinel into an honest absence.

    Read as a measurement, -255 is a plausible-looking disaster: it clamps
    to the bottom of the percent curve (10%) and classifies as the worst
    signal band, so a node that has simply never reported renders as a
    critical-red link and tooltips a literal "-255 dBm". None says what is
    actually true, and every consumer already has a way to show "no reading"
    because a device without the node feature set produces None too.
    """
    if rssi is None or rssi <= NO_READING_RSSI:
        return None
    return rssi


def rssi_to_percent(rssi: int | None) -> int | None:
    """Convert raw RSSI dBm to a 10-100% quality percentage.

    Uses a log10(1 + 9x) curve to compress the top end of the range,
    matching the frontend's ``rssiToPercent()`` in ``device.rules.ts``.
    Returns None for a missing reading, including the -255 sentinel.
    """
    rssi = normalize_rssi(rssi)
    if rssi is None:
        return None
    clamped = max(_RSSI_MIN, min(_RSSI_MAX, rssi))
    linear = (clamped - _RSSI_MIN) / (_RSSI_MAX - _RSSI_MIN)
    log_scale = math.log10(1 + 9 * linear)
    return round(_PCT_MIN + log_scale * (_PCT_MAX - _PCT_MIN))


def compute_signal_strength(conn: Any) -> int | None:
    """Compute poll-success ratio as a 0-100 integer percentage.

    Returns None when poll_count is 0 (no data yet). Uses int-truncation
    to match build_device_summary; both endpoints surface the same value.
    """
    poll_count = getattr(conn, "poll_count", None) if conn else None
    response_count = getattr(conn, "response_count", None) if conn else None
    if not poll_count or poll_count <= 0:
        return None
    if not response_count:
        return 0
    return int(response_count / poll_count * 100)


@dataclass(frozen=True, slots=True)
class NodeEntity:
    """Immutable snapshot of a node's system-level state.

    Raw fields come from the ``node`` feature set defined in
    ``src/mesh/features_desc.py``.  Firmware version floats are already
    normalised to one decimal place by ``MeshCodec._INBOUND_RULES`` on
    decode, so no rounding is required here.
    """

    # System status
    uptime: int
    mesh_rssi: int
    sys_temp: float
    do_id: bool

    # Firmware of the main SoC
    fw_main_cur: Optional[float]
    fw_main_set: Optional[float]
    fw_main_pct: int

    # Firmware of the coprocessor
    fw_coproc_cur: Optional[float]
    fw_coproc_set: Optional[float]
    fw_coproc_pct: int

    # Time and location
    utc_sync: bool
    lat: int
    lon: int
    elevation: int

    # Alarms
    alarm_state: int
    alarms_active: int
    alarms_rtn: int

    # ------------------------------------------------------------------
    # Computed properties
    # ------------------------------------------------------------------

    @property
    def is_identified(self) -> bool:
        """True when the device is in identify mode (flashing LEDs)."""
        return self.do_id is True

    @property
    def fw_main_update_available(self) -> bool:
        """True when a main SoC firmware update is pending."""
        return (
            self.fw_main_set is not None
            and self.fw_main_cur is not None
            and self.fw_main_set > 0
            and self.fw_main_set != self.fw_main_cur
        )

    @property
    def fw_coproc_update_available(self) -> bool:
        """True when a coprocessor firmware update is pending."""
        return (
            self.fw_coproc_set is not None
            and self.fw_coproc_cur is not None
            and self.fw_coproc_set > 0
            and self.fw_coproc_set != self.fw_coproc_cur
        )

    @property
    def location_set(self) -> bool:
        """True when the device has a nonzero GPS location."""
        return self.lat != 0 or self.lon != 0

    @property
    def has_active_alarm(self) -> bool:
        """True when any alarm bit is active."""
        return self.alarms_active != 0

    # ------------------------------------------------------------------
    # Factory
    # ------------------------------------------------------------------

    @classmethod
    def from_feature_data(cls, data: dict[str, Any]) -> NodeEntity:
        """Build a NodeEntity from a raw camelCase feature dict.

        Missing keys fall back to safe defaults so callers never need to
        pre-validate the dict.
        """
        return cls(
            uptime=data.get("uptime", 0),
            mesh_rssi=data.get("meshRssi", -255),
            sys_temp=data.get("sysTmp", 0.0),
            do_id=data.get("do_id", False),
            fw_main_cur=data.get("fwMainCur"),
            fw_main_set=data.get("fwMainSet"),
            fw_main_pct=data.get("fwMainPct", 0),
            fw_coproc_cur=data.get("fwCoprocCur"),
            fw_coproc_set=data.get("fwCoprocSet"),
            fw_coproc_pct=data.get("fwCoprocPct", 0),
            utc_sync=data.get("utcSync", False),
            lat=data.get("lat", 0),
            lon=data.get("lon", 0),
            elevation=data.get("elevation", 0),
            alarm_state=data.get("alarm", 0),
            alarms_active=data.get("alarms_active", 0),
            alarms_rtn=data.get("alarms_rtn", 0),
        )
