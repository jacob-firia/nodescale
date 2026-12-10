# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""PowerEntity — frozen value object for the generic battery reading of the pwr feature set.

Wraps the raw camelCase ``pwr`` dict and exposes the readings every device
with a battery reports the same way: input and battery voltage and current,
the battery's temperature and state of charge, and the power they make. What a
device's charging electronics report beyond that is read by the product's
pack (``src.core.devices.rules.power_status_fields``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# ---------------------------------------------------------------------------
# Battery voltage threshold for absent/disconnected battery detection
# ---------------------------------------------------------------------------

BATTERY_VOLTAGE_ABSENT_THRESHOLD = 0.5

#: ``pwr.batSoc`` from a node on which nothing measures a battery
#: (``features_core.PWR_BATSOC_NOT_MEASURED``). A node's battery can be
#: disconnected, and then its SoC is 0 and low; a node that has no battery
#: monitor at all has no SoC, and must not read as an empty battery.
BATTERY_SOC_NOT_MEASURED = 255


def reported_bat_soc(raw: Any) -> int | None:
    """The node's reported SoC, or ``None`` when it reports none.

    ``None`` for a missing reading and for ``BATTERY_SOC_NOT_MEASURED``; the
    raw 0-100 reading otherwise, with no voltage correction.
    """
    if raw is None:
        return None
    soc = int(raw)
    return None if soc == BATTERY_SOC_NOT_MEASURED else soc


#: ``pwr.tmpBat``, the battery's temperature as the node converts it. The
#: firmware's own markers for no reading: -100 before the first conversion, -40
#: clamped when the sensor reads open, 200 when it reads shorted.
BATTERY_TEMP_NOT_READ_C = -100.0
#: An open sensor converts to -40 °C or below, and the conversion's error
#: reaches up to about -30 °C. Every reading at or below this floor is
#: therefore an absent sensor, not a battery that cold.
BATTERY_TEMP_OPEN_NTC_FLOOR_C = -30.0
#: At or above this the sensor reads shorted (the firmware's 200 °C marker).
BATTERY_TEMP_SHORTED_C = 200.0


def reported_battery_temp_c(raw: Any) -> float | None:
    """The battery temperature, or ``None`` when no sensor stands behind it.

    ``None`` for a missing reading and for the readings an absent, open or
    shorted sensor produces (see the constants above); the reading otherwise.
    """
    if raw is None:
        return None
    temp = float(raw)
    if temp <= BATTERY_TEMP_OPEN_NTC_FLOOR_C or temp >= BATTERY_TEMP_SHORTED_C:
        return None
    return temp


def compute_effective_bat_soc(soc: int | None, voltage: float | None) -> int | None:
    """Return voltage-corrected battery SoC.

    ``None`` when there is no reading, including a node that measures no
    battery. When the battery voltage is below the absent threshold, the
    firmware SoC reading is unreliable — override to 0. Otherwise return the
    raw SoC.
    """
    soc = reported_bat_soc(soc)
    if soc is None:
        return None
    if voltage is not None and voltage < BATTERY_VOLTAGE_ABSENT_THRESHOLD:
        return 0
    return soc


@dataclass(frozen=True, slots=True)
class PowerEntity:
    """Immutable snapshot of a device's generic battery reading.

    Raw fields come from the ``pwr`` feature set.
    """

    # Input measurements
    v_in: float
    i_in: float

    # Battery measurements
    v_bat: float
    i_bat: float
    tmp_bat: float
    bat_soc: int

    # ------------------------------------------------------------------
    # Computed properties
    # ------------------------------------------------------------------

    @property
    def effective_bat_soc(self) -> int | None:
        """Voltage-corrected battery SoC (0 if the battery is absent).

        ``None`` when the node measures no battery at all.
        """
        return compute_effective_bat_soc(self.bat_soc, self.v_bat)

    @property
    def is_low_battery(self) -> bool:
        """True when battery SoC is below 20%."""
        return self.bat_soc < 20

    @property
    def input_power_watts(self) -> float:
        """Input power in watts (V_in * I_in)."""
        return self.v_in * self.i_in

    @property
    def battery_power_watts(self) -> float:
        """Battery power in watts (V_bat * |I_bat|)."""
        return self.v_bat * abs(self.i_bat)

    # ------------------------------------------------------------------
    # Factory
    # ------------------------------------------------------------------

    @classmethod
    def from_feature_data(cls, data: dict[str, Any]) -> PowerEntity:
        """Build a PowerEntity from a raw camelCase feature dict.

        Missing keys fall back to safe defaults so callers never need to
        pre-validate the dict.
        """
        return cls(
            v_in=data.get("vIn", 0.0),
            i_in=data.get("iIn", 0.0),
            v_bat=data.get("vBat", 0.0),
            i_bat=data.get("iBat", 0.0),
            tmp_bat=data.get("tmpBat", 0.0),
            bat_soc=data.get("batSoc", 0),
        )
