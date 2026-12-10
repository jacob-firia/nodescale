// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A pack's alarm detail (`WebPack.alarmDetail`), which a product composes to
 * word the alarms its threshold source gives more than one reading against a
 * trip and a return level. Without one an alarm reads generically
 * (`alarm.rules.test.ts`); with one, the pack's sensor reading, sentence and
 * value take the generic ones' place for the alarms it answers for.
 */
import { afterEach, describe, it, expect } from 'vitest'
import {
  alarmLiveValue,
  formatSensorDisplay,
  generateAlarmDescription,
} from './alarm.rules'
import {
  clearAlarmDetail,
  registerAlarmDetail,
} from '../../../shared/ui/alarm-detail-slots'
import type { AlarmDetail as Alarm } from '../../../shared/api/generated/types.gen'

function buildAlarm(overrides: Partial<Alarm> = {}): Alarm {
  return {
    id: '1',
    alarmId: 1,
    nodeId: '1',
    nodeName: 'node-01',
    active: false,
    acknowledged: false,
    hasSensorError: false,
    sensorErrors: [],
    causality: 'threshold',
    threshold: 85,
    thresholdUnit: '°C',
    tripValue: 90,
    message: 'Temperature threshold exceeded',
    sensorName: 'CH-1',
    ...overrides,
  } as Alarm
}

const tempFormatter = {
  display: (c: number | null | undefined) => (c != null ? `${c}°C` : '-'),
  displayDelta: (c: number | null | undefined) =>
    c != null ? `${c}°C` : '-',
}

afterEach(clearAlarmDetail)

describe('formatSensorDisplay — with a pack', () => {
  it("returns the pack's reading of the alarm's sensors when it gives one", () => {
    registerAlarmDetail('gauge', {
      sensorDisplay: alarm =>
        alarm.alarmId === 7 ? `${alarm.sensorName} and its twin` : undefined,
    })
    expect(formatSensorDisplay(buildAlarm({ alarmId: 7 }))).toBe(
      'CH-1 and its twin'
    )
    expect(formatSensorDisplay(buildAlarm({ alarmId: 8 }))).toBe('CH-1')
  })

  it('returns dash without a sensor name, whatever the pack says', () => {
    registerAlarmDetail('gauge', { sensorDisplay: () => 'twin' })
    const alarm = buildAlarm({ sensorName: null })
    expect(formatSensorDisplay(alarm)).toBe('-')
  })
})

describe('alarmLiveValue — with a pack', () => {
  it("is the pack's value when the kind gives none", () => {
    registerAlarmDetail('gauge', { liveValue: () => 40 })
    expect(alarmLiveValue(buildAlarm())).toBe(40)
  })

  it("is the kind's reading over the pack's", () => {
    registerAlarmDetail('gauge', { liveValue: () => 40 })
    expect(alarmLiveValue({ ...buildAlarm(), liveValue: 12.2 })).toBe(12.2)
    expect(alarmLiveValue({ ...buildAlarm(), liveValue: null })).toBeNull()
  })
})

describe('generateAlarmDescription — with a pack', () => {
  it("uses the pack's sentence for an alarm it words", () => {
    registerAlarmDetail('gauge', {
      describe: (alarm, format) =>
        alarm.causality === 'rate'
          ? `rising past ${format.value(5, '°C')}/min`
          : undefined,
    })
    const rate = buildAlarm({ causality: 'rate' })
    expect(generateAlarmDescription(rate, tempFormatter)).toBe(
      'rising past 5°C/min'
    )
    expect(generateAlarmDescription(buildAlarm(), tempFormatter)).toBe(
      'CH-1 reached 90°C (threshold: 85°C)'
    )
  })

  it('leaves a sensor error to the framework, whatever the pack says', () => {
    registerAlarmDetail('gauge', { describe: () => 'pack sentence' })
    const alarm = buildAlarm({ causality: 'sensor_error', sensorErrors: [] })
    expect(generateAlarmDescription(alarm, tempFormatter)).toBe(
      'Sensor error detected'
    )
  })
})
