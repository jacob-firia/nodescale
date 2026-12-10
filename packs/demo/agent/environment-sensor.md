---
name: environment-sensor
summary: What a temperature and humidity node reports in its envsns set, its settings and their ranges, and its five alarms in words.
kind: guide
---
<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# The environment sensor

A node running the reference application's `envsensor` reads air temperature and humidity
from a sensor board and reports them in the feature set `envsns`. The schema
(`GET /api/v1/nodes/{id}/advanced/schema`) gives every property's label, unit and range;
this topic says what they mean.

## What it reports

| Property | Meaning |
|---|---|
| `air_temp` | Air temperature, °C, -40 to 125, one decimal |
| `humidity` | Relative humidity, %RH, 0 to 100 |
| `sensor_ok` | Whether the sensor board answers. When it reads No, the two readings are old |

## Its settings

All are persistent: a write rides every poll until the node reports it back (see
[change an alarm threshold](change-an-alarm-threshold.md) for the steps).

| Property | Meaning | Range |
|---|---|---|
| `sample_interval` | Seconds between readings | 1 to 3600, whole seconds |
| `heater_en` | The sensor chip's heater, which clears condensation; while On it is pulsed after each reading | Off or On |
| `temp_high` | Temperature high alarm, °C | -40 to 125 |
| `temp_low` | Temperature low alarm, °C | -40 to 125 |
| `hum_high` | Humidity high alarm, %RH | 0 to 100 |
| `hum_low` | Humidity low alarm, %RH | 0 to 100 |
| `alarm_hyst` | How far a reading must come back past a threshold before its alarm returns to normal | 0 to 20 |

A value outside its range is refused by the node: the write stays pending and the node keeps
its old value.

## Its alarms

`alarms_active` holds one bit per alarm, `alarms_rtn` the ones that returned to normal, and
`alarm` the set's overall state (Normal, Alarm, Unknown, Returned to normal).

| Bit | Alarm | Severity | Means |
|---|---|---|---|
| 0 | Temperature high | warning | `air_temp` rose above `temp_high` |
| 1 | Temperature low | warning | `air_temp` fell below `temp_low` |
| 2 | Humidity high | warning | `humidity` rose above `hum_high` |
| 3 | Humidity low | info | `humidity` fell below `hum_low` |
| 4 | Sensor board absent | critical | the sensor stopped answering; the readings are old |

An alarm returns to normal once its reading is back past the threshold by `alarm_hyst`.
Sensor board absent comes first: while it is active, the four threshold alarms say nothing
about the air.
