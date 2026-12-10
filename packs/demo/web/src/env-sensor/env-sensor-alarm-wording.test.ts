// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import { envSensorAlarmWording } from './env-sensor-alarm-wording'

const format = {
  value: (v: number, unit?: string | null) => `${v.toFixed(1)}${unit ?? ''}`,
  difference: (v: number, unit?: string | null) =>
    `${v.toFixed(1)}${unit ?? ''}`,
}

const device = {
  kind: 'env_sensor',
  id: 'node-1',
  envSensor: {
    airTemp: 12.2,
    humidity: 61.1,
    tempHigh: 8,
    tempLow: -5,
    humHigh: 95,
    humLow: 20,
    conditions: [
      {
        id: 'temp_high',
        label: 'Temperature above temp_high threshold',
        active: true,
        returnedToNormal: false,
      },
      {
        id: 'hum_low',
        label: 'Humidity below hum_low threshold',
        active: false,
        returnedToNormal: false,
      },
      {
        id: 'board_absent',
        label: 'Sensor board not responding',
        active: false,
        returnedToNormal: false,
      },
    ],
  },
}

const alarm = (message: string) => ({ message, type: 'high_temperature' })

describe('envSensorAlarmWording', () => {
  it('names the reading and the threshold, and gives the air temperature now', () => {
    expect(
      envSensorAlarmWording(
        alarm('Temperature above temp_high threshold'),
        device,
        format
      )
    ).toEqual({
      message: 'Air temperature above the 8.0°C threshold',
      sensorName: 'Air temperature',
      unit: '°C',
      currentValue: 12.2,
      thresholdValue: 8,
    })
  })

  it("colours the type pill by the alarm's tier", () => {
    const at = (severity: 'critical' | 'warning' | 'info') =>
      envSensorAlarmWording(
        { ...alarm('Temperature above temp_high threshold'), severity },
        device,
        format
      )?.typeColor
    expect(at('warning')).toBe('orange')
    expect(at('critical')).toBe('red')
    expect(at('info')).toBeUndefined()
  })

  it('gives a humidity threshold in percent, with no temperature', () => {
    expect(
      envSensorAlarmWording(
        alarm('Humidity below hum_low threshold'),
        device,
        format
      )
    ).toEqual({
      message: 'Humidity below the 20% threshold',
      sensorName: 'Humidity',
    })
  })

  it('leaves an alarm with no threshold as recorded', () => {
    expect(
      envSensorAlarmWording(
        alarm('Sensor board not responding'),
        device,
        format
      )
    ).toBeUndefined()
  })

  it('leaves an alarm it does not recognise as recorded', () => {
    expect(
      envSensorAlarmWording(alarm('Something else'), device, format)
    ).toBeUndefined()
  })

  it('keeps the label when the threshold is unknown', () => {
    const unknown = {
      ...device,
      envSensor: { ...device.envSensor, tempHigh: null },
    }
    expect(
      envSensorAlarmWording(
        alarm('Temperature above temp_high threshold'),
        unknown,
        format
      )
    ).toEqual({
      sensorName: 'Air temperature',
      unit: '°C',
      currentValue: 12.2,
    })
  })
})
