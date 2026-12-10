# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The environmental sensor's device kind (``env_sensor``, role ``envsensor``)."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from src.core.devices.rules.device_classification import DeviceKind

if TYPE_CHECKING:
    from src.core.devices.rules.device_classification import FeatureData


def env_sensor_temperatures(feature_data: FeatureData) -> list[float | None]:
    """The environmental sensor's air temperature (``envsns.air_temp``), its one channel.

    No reading for a node without the set, or before the sensor has measured (it
    reports NaN until then).
    """
    envsns = feature_data("envsns")
    air_temp = envsns.get("air_temp") if envsns is not None else None
    if isinstance(air_temp, bool) or not isinstance(air_temp, int | float) or math.isnan(air_temp):
        return []
    return [float(air_temp)]


#: The environmental sensor, classified after every kind of lower priority.
ENV_SENSOR = DeviceKind(
    "env_sensor",
    "envsensor",
    40,
    in_service_moves_hardware=False,
    label="Environmental sensor",
    # Its air temperature, in the device's and the site's temperature trends.
    temperatures=env_sensor_temperatures,
)
