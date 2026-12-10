# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Environmental sensing: mikroBUS temp/humidity click board with alarms.

The reference application's *feature set* (``packs/demo/features_demo.py``,
``ENVSNS_FEATURE``), generated into ``packs/demo/gen/nodescale_features/envsns.py``, which
``firmware/python/gen/nodescale_features/`` links to.
The ``envsensor`` application registers it and owns its ``READ`` properties;
the gateway writes the ``RW`` and ``RW_NV`` ones, which persist in NV for
``RW_NV``.

::

    from nodescale import dm
    from nodescale_features import envsns

    dm.register(envsns)
    dm.set(envsns, envsns.AIR_TEMP, 21.5)
    dm.alarm_set(envsns, envsns.ENVSNS_ALM_TEMP_HIGH, False)
    interval = dm.get(envsns, envsns.SAMPLE_INTERVAL)
"""

from typing import Final

NAME: Final = "envsns"
"""The *feature set*'s name."""

KEY: Final = 64
"""Its feature key."""

SCHEMA: bytes
"""What ``nodescale.dm.register()`` builds the *feature set* from."""

AIR_TEMP: Final = 1
"""Air temperature (C). ``float``, ``READ``; NaN until the first sample."""

HUMIDITY: Final = 2
"""Relative humidity (%). ``float``, ``READ``; NaN until the first sample."""

SENSOR_OK: Final = 3
"""Temp/humidity sensor responding. ``bool``, ``READ``."""

SAMPLE_INTERVAL: Final = 4
"""Sensor sample interval (seconds). ``uint16``, ``RW_NV``, init 10."""

HEATER_EN: Final = 5
"""Enable sensor on-chip heater (condensation clearing). ``bool``, ``RW_NV``."""

TEMP_HIGH: Final = 6
"""High-temperature alarm threshold (C). ``float``, ``RW_NV``, init 60.0."""

TEMP_LOW: Final = 7
"""Low-temperature alarm threshold (C). ``float``, ``RW_NV``, init -20.0."""

HUM_HIGH: Final = 8
"""High-humidity alarm threshold (%). ``float``, ``RW_NV``, init 85.0."""

HUM_LOW: Final = 9
"""Low-humidity alarm threshold (%). ``float``, ``RW_NV``, init 15.0."""

ALARM_HYST: Final = 10
"""Return-to-normal hysteresis band applied to all thresholds (deg C / %RH). ``float``, ``RW_NV``, init 2.0."""

ALARM: Final = 20
"""Overall alarm state, an ``ALARM_STATE_*`` value. ``uint8``, ``READ``; ``nodescale.dm.alarm_set()`` keeps it."""

ALARMS_ACTIVE: Final = 21
"""Bitmask of alarm IDs currently active. ``uint64``, ``READ``; ``nodescale.dm.alarm_set()`` keeps it."""

ALARMS_RTN: Final = 22
"""Bitmask of alarm IDs returned to normal. ``uint64``, ``READ``; ``nodescale.dm.alarm_set()`` keeps it."""

ALARMS_ACK: Final = 23
"""Write to acknowledge RTN alarms. ``uint64``, ``RW``: the gateway writes it and the core applies it."""

ENVSNS_ALM_TEMP_HIGH: Final = 0
"""Alarm ID: temperature above ``temp_high``."""

ENVSNS_ALM_TEMP_LOW: Final = 1
"""Alarm ID: temperature below ``temp_low``."""

ENVSNS_ALM_HUM_HIGH: Final = 2
"""Alarm ID: humidity above ``hum_high``."""

ENVSNS_ALM_HUM_LOW: Final = 3
"""Alarm ID: humidity below ``hum_low``."""

ENVSNS_ALM_BRD_ABSENT: Final = 4
"""Alarm ID: sensor board not responding."""

ALARM_STATE_NO_ALARM: Final = 0
"""``alarm``: no alarm condition."""

ALARM_STATE_ALARM: Final = 1
"""``alarm``: active alarm."""

ALARM_STATE_UNKNOWN: Final = 2
"""``alarm``: state not yet determined."""

ALARM_STATE_RETURNED_TO_NORMAL: Final = 3
"""``alarm``: alarm cleared, awaiting ack."""
