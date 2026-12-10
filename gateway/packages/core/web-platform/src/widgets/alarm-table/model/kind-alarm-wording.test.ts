// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import type { AlarmDetail as Alarm } from '../../../shared/api/generated/types.gen'
import type { DeviceKindDefinition } from '../../../device-registry/contract'
import { withKindAlarmWording } from './kind-alarm-wording'

const alarm = (over: Partial<Alarm> = {}): Alarm =>
  ({
    id: 'a1',
    nodeId: 'wp-1',
    message: 'Temperature above temp_high threshold',
    type: 'high_temperature',
    sensorName: null,
    ...over,
  }) as Alarm

const format = {
  value: (v: number, unit?: string | null) => `${v.toFixed(1)}${unit ?? ''}`,
  difference: (v: number, unit?: string | null) =>
    `${v.toFixed(1)}${unit ?? ''}`,
}

const worded = {
  kind: 'sensor',
  alarmWording: (_a: unknown, device: unknown, f: typeof format) => {
    const d = device as { reading: number; limit: number }
    return {
      message: `Reading above the ${f.value(d.limit, '°C')} threshold`,
      sensorName: 'Reading',
      unit: '°C',
      currentValue: d.reading,
      thresholdValue: d.limit,
      typeColor: 'orange',
    }
  },
} as unknown as DeviceKindDefinition

const kindOf = (kind: string) => (kind === 'sensor' ? worded : undefined)

describe('withKindAlarmWording', () => {
  it("puts the kind's message, sensor and current value on its device's alarm", () => {
    const [row] = withKindAlarmWording(
      [alarm()],
      [{ kind: 'sensor', id: 'wp-1', reading: 12.2, limit: 8 } as never],
      kindOf,
      format
    )
    expect(row?.message).toBe('Reading above the 8.0°C threshold')
    expect(row?.sensorName).toBe('Reading')
    expect(row?.liveValue).toBe(12.2)
    expect(row?.liveValueUnit).toBe('°C')
    expect(row?.threshold).toBe(8)
    // The kind's threshold is in the unit the kind names.
    expect(row?.thresholdUnit).toBe('°C')
    expect(row?.typeColor).toBe('orange')
    expect(row?.messageFromKind).toBe(true)
  })

  it("keeps the record's own threshold over the kind's", () => {
    const [row] = withKindAlarmWording(
      [alarm({ threshold: 30, thresholdUnit: '%RH' })],
      [{ kind: 'sensor', id: 'wp-1', reading: 12.2, limit: 8 } as never],
      kindOf,
      format
    )
    expect(row?.threshold).toBe(30)
    expect(row?.thresholdUnit).toBe('%RH')
  })

  it("gives a kind's values that name no unit none of their own", () => {
    const unitless = {
      kind: 'sensor',
      alarmWording: () => ({ currentValue: 61.5, thresholdValue: 60 }),
    } as unknown as DeviceKindDefinition
    const [bare] = withKindAlarmWording(
      [alarm()],
      [{ kind: 'sensor', id: 'wp-1' }],
      () => unitless,
      format
    )
    // A bare threshold, and the value in the unit of the record's threshold.
    expect(bare?.threshold).toBe(60)
    expect(bare?.thresholdUnit).toBeNull()
    expect(bare?.liveValue).toBe(61.5)
    expect(bare?.liveValueUnit).toBeUndefined()
  })

  it('keeps the record as it is for a kind with no wording', () => {
    const rows = [alarm()]
    const out = withKindAlarmWording(
      rows,
      [{ kind: 'other', id: 'wp-1' }],
      kindOf,
      format
    )
    expect(out).toBe(rows)
  })

  it('keeps the record as it is before the devices have loaded', () => {
    const rows = [alarm()]
    expect(withKindAlarmWording(rows, undefined, kindOf, format)).toBe(rows)
  })

  it('keeps any field the kind leaves out', () => {
    const partial = {
      kind: 'sensor',
      alarmWording: () => ({ sensorName: 'Reading' }),
    } as unknown as DeviceKindDefinition
    const [row] = withKindAlarmWording(
      [alarm()],
      [{ kind: 'sensor', id: 'wp-1' }],
      () => partial,
      format
    )
    expect(row?.message).toBe('Temperature above temp_high threshold')
    expect(row?.messageFromKind).toBeUndefined()
    expect(row?.liveValue).toBeUndefined()
  })
})
