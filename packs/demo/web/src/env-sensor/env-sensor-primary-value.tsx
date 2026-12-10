// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The environmental sensor's cell in the site list's Primary Value column:
 * its air temperature, in the site's unit, red while a temperature alarm
 * (high or low) is active. Humidity stays on the device page; the list shows
 * one value per row, and temperature is the one the sensor's alarms are about.
 */
import type { ReactElement } from 'react'
import { IconTemperature } from '@tabler/icons-react'
import type { DeviceKindPrimaryValueCellProps } from '@iot/web-platform'
import { useTemperatureFormatter } from '@iot/web-platform/shared/hooks'
import {
  DimmedDash,
  PrimaryValueCell,
} from '@iot/web-platform/shared/ui/primary-value-cell'

/** The parts of the sensor's view model this cell reads. */
interface SensorReading {
  readonly airTemp: number | null
  readonly conditions: readonly {
    readonly id: string
    readonly active: boolean
  }[]
}

const TEMPERATURE_ALARMS: ReadonlySet<string> = new Set([
  'temp_high',
  'temp_low',
])

/** The sensor block of a kind view model, or null for any other payload. */
function readingOf(vm: unknown): SensorReading | null {
  if (typeof vm !== 'object' || vm === null) return null
  const block = (vm as { envSensor?: unknown }).envSensor
  if (typeof block !== 'object' || block === null) return null
  return block as SensorReading
}

export function EnvSensorPrimaryValue({
  vm,
  size,
}: DeviceKindPrimaryValueCellProps): ReactElement {
  const temp = useTemperatureFormatter()
  const reading = readingOf(vm)
  if (reading?.airTemp == null) {
    return <DimmedDash size={size} label="No reading yet" />
  }
  const inAlarm = reading.conditions.some(
    c => c.active && TEMPERATURE_ALARMS.has(c.id)
  )
  return (
    <PrimaryValueCell
      label="Air temperature"
      icon={IconTemperature}
      value={temp.display(reading.airTemp)}
      size={size}
      tone={inAlarm ? 'red' : undefined}
    />
  )
}
