# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# Which envsns alarms are active (firmware/python/docs/EnvSensor.md 2.2). Plain
# Python, so the host tests run it as is. The core's data model keeps the rest
# of the alarm quartet: nodescale.dm.alarm_set() moves a cleared bit to
# alarms_rtn, and the gateway's alarms_ack clears it from there.

# Bit numbers, as in nodescale_features.envsns (envsns_alarm_id_t).
TEMP_HIGH = 0
TEMP_LOW = 1
HUM_HIGH = 2
HUM_LOW = 3
BRD_ABSENT = 4


def _latch(active, bit, value, threshold, hyst, high):
    on = active & (1 << bit)
    if high:
        on = (value >= threshold - hyst) if on else (value > threshold)
    else:
        on = (value <= threshold + hyst) if on else (value < threshold)
    return (active | (1 << bit)) if on else (active & ~(1 << bit))


def evaluate(active, sensor_ok, temp, hum, limits):
    """The alarm bits after one sample.

    active    the bits before it
    limits    (temp_high, temp_low, hum_high, hum_low, alarm_hyst)

    A high alarm latches above its threshold and clears only below threshold
    minus the hysteresis; a low alarm the mirror image. Board-absent follows
    sensor_ok directly. With no reading the threshold alarms keep their state:
    nothing new is known about them.
    """
    temp_high, temp_low, hum_high, hum_low, hyst = limits
    if sensor_ok:
        active = _latch(active, TEMP_HIGH, temp, temp_high, hyst, True)
        active = _latch(active, TEMP_LOW, temp, temp_low, hyst, False)
        active = _latch(active, HUM_HIGH, hum, hum_high, hyst, True)
        active = _latch(active, HUM_LOW, hum, hum_low, hyst, False)
        active &= ~(1 << BRD_ABSENT)
    else:
        active |= 1 << BRD_ABSENT
    return active
