// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The environmental sensor's alarms in an operator's words.
 *
 * An alarm record carries the data model's label ("Temperature above temp_high
 * threshold"), which names a setting rather than a value. The sensor's view
 * model holds the setting's value and the reading now, so the alarm list can
 * say "Air temperature above the 8.0°C threshold" and show 12.2°C as current.
 * The record's label matches one of the view model's conditions, which is how
 * the alarm finds its condition.
 */

import type {
  DeviceKindAlarm,
  DeviceKindAlarmFormat,
  DeviceKindAlarmWording,
} from '@iot/web-platform'
import { CELSIUS_UNIT } from '@iot/web-platform/shared/lib'
import type {
  EnvSensorCondition,
  EnvSensorViewModel,
} from '@iot/web-platform/shared/api/generated/types.gen'

const AIR_TEMPERATURE = 'Air temperature'
const HUMIDITY = 'Humidity'

function percent(value: number): string {
  return `${Number(value.toFixed(1))}%`
}

export function envSensorAlarmWording(
  alarm: DeviceKindAlarm,
  device: unknown,
  format: DeviceKindAlarmFormat
): DeviceKindAlarmWording | undefined {
  const sensor = (device as { envSensor?: EnvSensorViewModel }).envSensor
  if (!sensor) return undefined
  const condition = sensor.conditions.find(
    (c: EnvSensorCondition) => c.label === alarm.message
  )
  if (!condition) return undefined

  // The pill takes the alarm's tier: orange for a warning, red for critical,
  // so it never reads red beside a Warning severity.
  const typeColor =
    alarm.severity === 'warning'
      ? 'orange'
      : alarm.severity === 'critical'
        ? 'red'
        : undefined
  const tier = typeColor !== undefined ? { typeColor } : {}

  const air = sensor.airTemp ?? undefined
  const temperature = (
    side: 'above' | 'below',
    limit: number | null | undefined
  ): DeviceKindAlarmWording => ({
    ...tier,
    sensorName: AIR_TEMPERATURE,
    unit: CELSIUS_UNIT,
    ...(limit != null && {
      message: `${AIR_TEMPERATURE} ${side} the ${format.value(limit, CELSIUS_UNIT)} threshold`,
      thresholdValue: limit,
    }),
    ...(air !== undefined && { currentValue: air }),
  })
  const humidity = (
    side: 'above' | 'below',
    limit: number | null | undefined
  ): DeviceKindAlarmWording => ({
    ...tier,
    sensorName: HUMIDITY,
    ...(limit != null && {
      message: `${HUMIDITY} ${side} the ${percent(limit)} threshold`,
    }),
  })

  switch (condition.id) {
    case 'temp_high':
      return temperature('above', sensor.tempHigh)
    case 'temp_low':
      return temperature('below', sensor.tempLow)
    case 'hum_high':
      return humidity('above', sensor.humHigh)
    case 'hum_low':
      return humidity('below', sensor.humLow)
    default:
      return undefined
  }
}
