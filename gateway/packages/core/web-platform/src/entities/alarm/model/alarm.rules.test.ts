// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, it, expect } from 'vitest'
import {
  alarmLiveValue,
  alarmLiveValueUnit,
  formatAlarmLiveValue,
  getCausalityIcon,
  formatSensorDisplay,
  getAcknowledgeButtonState,
  generateAlarmDescription,
  findNextAcknowledgeable,
  alarmRecovery,
  alarmMiddleMetric,
  alarmDurationSeconds,
  formatAlarmValue,
} from './alarm.rules'
import {
  clearAlarmDetail,
  registerAlarmDetail,
} from '../../../shared/ui/alarm-detail-slots'
import { Timestamp } from '../../../shared/lib/timestamp'
import { makeStaticFormatter } from '../../../shared/lib/temperature.utils'
import type {
  AlarmDetail as Alarm,
  AlarmType,
} from '../../../shared/api/generated/types.gen'

// Minimal alarm builder for shared/lib tests
function buildAlarm(overrides: Partial<Alarm> = {}): Alarm {
  return {
    id: 1,
    nodeId: 1,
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

// Simple temperature formatter for testing
const tempFormatter = {
  display: (c: number | null | undefined) => (c != null ? `${c}°C` : '-'),
  displayDelta: (c: number | null | undefined) =>
    c != null ? `${c}°C` : '-',
}

describe('getCausalityIcon', () => {
  it('returns fire for threshold causality', () => {
    expect(getCausalityIcon('threshold')).toBe('fire')
  })

  it('returns bolt for rate causality', () => {
    expect(getCausalityIcon('rate')).toBe('bolt')
  })

  it('returns fire for both causality', () => {
    expect(getCausalityIcon('both')).toBe('fire')
  })

  it('returns toggle for binary causality', () => {
    expect(getCausalityIcon('binary')).toBe('toggle')
  })

  it('returns warning for sensor_error causality', () => {
    expect(getCausalityIcon('sensor_error')).toBe('warning')
  })

  it('returns question for unknown causality', () => {
    expect(getCausalityIcon('unknown')).toBe('question')
  })

  it('returns question for null causality', () => {
    expect(getCausalityIcon(null)).toBe('question')
  })

  it('returns question for undefined causality', () => {
    expect(getCausalityIcon(undefined)).toBe('question')
  })
})

describe('formatSensorDisplay', () => {
  it('returns dash when sensorName is absent', () => {
    const alarm = buildAlarm({ sensorName: null as unknown as string })
    expect(formatSensorDisplay(alarm)).toBe('-')
  })

  it('returns sensor name for single sensor', () => {
    const alarm = buildAlarm({ sensorName: 'CH-1' })
    expect(formatSensorDisplay(alarm)).toBe('CH-1')
  })
})

describe('alarmLiveValue', () => {
  it("is the kind's reading when the kind gives one", () => {
    expect(alarmLiveValue({ ...buildAlarm(), liveValue: 12.2 })).toBe(12.2)
    expect(alarmLiveValue({ ...buildAlarm(), liveValue: null })).toBeNull()
  })

  it('is none when the kind gives none', () => {
    expect(alarmLiveValue(buildAlarm())).toBeNull()
  })
})

describe('alarmLiveValueUnit', () => {
  it('is the unit the kind names with its reading', () => {
    const alarm = { ...buildAlarm({ thresholdUnit: '°C' }), liveValue: 3.3 }
    expect(alarmLiveValueUnit({ ...alarm, liveValueUnit: 'V' })).toBe('V')
    expect(alarmLiveValueUnit({ ...alarm, liveValueUnit: null })).toBeNull()
  })

  it("is the threshold's unit otherwise", () => {
    expect(alarmLiveValueUnit(buildAlarm({ thresholdUnit: '%RH' }))).toBe('%RH')
    expect(alarmLiveValueUnit(buildAlarm({ thresholdUnit: null }))).toBeNull()
  })
})

describe('formatAlarmLiveValue', () => {
  const fahrenheit = makeStaticFormatter('F')

  it('converts a value in degrees Celsius to the site temperature unit', () => {
    const alarm = { ...buildAlarm({ thresholdUnit: '°C' }), liveValue: 40 }
    expect(formatAlarmLiveValue(alarm, fahrenheit)).toBe('104.0°F')
  })

  it('shows a value in any other unit as served', () => {
    const alarm = { ...buildAlarm({ thresholdUnit: '%RH' }), liveValue: 61.5 }
    expect(formatAlarmLiveValue(alarm, fahrenheit)).toBe('61.5 %RH')
  })

  it('shows a value with no unit as a bare number, and none as a dash', () => {
    const alarm = { ...buildAlarm({ thresholdUnit: null }), liveValue: 7 }
    expect(formatAlarmLiveValue(alarm, fahrenheit)).toBe('7.0')
    expect(formatAlarmLiveValue(buildAlarm(), fahrenheit)).toBe('-')
  })
})

describe('getAcknowledgeButtonState', () => {
  it('returns acknowledged when alarm is acknowledged', () => {
    const alarm = buildAlarm({ acknowledged: true })
    expect(getAcknowledgeButtonState(alarm)).toBe('acknowledged')
  })

  it('returns awaiting-rtn when alarm is active and not acknowledged', () => {
    const alarm = buildAlarm({ acknowledged: false, active: true })
    expect(getAcknowledgeButtonState(alarm)).toBe('awaiting-rtn')
  })

  it('returns acknowledge when alarm has RTN and is not acknowledged', () => {
    const alarm = buildAlarm({ acknowledged: false, active: false })
    expect(getAcknowledgeButtonState(alarm)).toBe('acknowledge')
  })
})

describe('generateAlarmDescription', () => {
  it('describes sensor error when causality is sensor_error', () => {
    const alarm = buildAlarm({
      causality: 'sensor_error',
      sensorErrors: [0], // sensorErrors is Array<number>
    })
    expect(generateAlarmDescription(alarm, tempFormatter)).toBe(
      'Sensor error detected on 1 channel'
    )
  })

  it('pluralizes channels for multiple sensor errors', () => {
    const alarm = buildAlarm({
      causality: 'sensor_error',
      sensorErrors: [0, 1],
    })
    expect(generateAlarmDescription(alarm, tempFormatter)).toContain(
      '2 channels'
    )
  })

  it('describes sensor error when hasSensorError is true', () => {
    const alarm = buildAlarm({ hasSensorError: true, sensorErrors: [] })
    expect(generateAlarmDescription(alarm, tempFormatter)).toBe(
      'Sensor error detected'
    )
  })

  it('describes threshold for single sensor alarm', () => {
    const alarm = buildAlarm({
      threshold: 85,
      tripValue: 90,
    })
    const desc = generateAlarmDescription(alarm, tempFormatter)
    expect(desc).toContain('CH-1')
    expect(desc).toContain('90°C')
    expect(desc).toContain('85°C')
  })

  it('describes a threshold in the unit the gateway serves with it, not as a temperature', () => {
    const fahrenheit = makeStaticFormatter('F')
    const humidity = buildAlarm({
      threshold: 80,
      thresholdUnit: '%RH',
      tripValue: 86.5,
    })
    expect(generateAlarmDescription(humidity, fahrenheit)).toBe(
      'CH-1 reached 86.5 %RH (threshold: 80.0 %RH)'
    )
    const volts = buildAlarm({
      threshold: 11,
      thresholdUnit: 'V',
      tripValue: 10.4,
    })
    expect(generateAlarmDescription(volts, fahrenheit)).toBe(
      'CH-1 reached 10.4 V (threshold: 11.0 V)'
    )
  })

  it('converts a threshold in degrees Celsius to the site temperature unit', () => {
    expect(
      generateAlarmDescription(buildAlarm(), makeStaticFormatter('F'))
    ).toBe('CH-1 reached 194.0°F (threshold: 185.0°F)')
  })

  it('shows a threshold with no unit as a bare number', () => {
    const alarm = buildAlarm({ thresholdUnit: null })
    expect(generateAlarmDescription(alarm, tempFormatter)).toBe(
      'CH-1 reached 90.0 (threshold: 85.0)'
    )
  })

  it('describes threshold for single sensor alarm without tripValue', () => {
    const alarm = buildAlarm({
      threshold: 85,
      tripValue: null,
    })
    const desc = generateAlarmDescription(alarm, tempFormatter)
    expect(desc).toContain('threshold')
  })

  it('falls back to alarm message when no threshold or rate', () => {
    const alarm = buildAlarm({
      threshold: null,
      causality: 'unknown',
      message: 'Generic alarm',
    })
    expect(generateAlarmDescription(alarm, tempFormatter)).toBe('Generic alarm')
  })
})

describe('findNextAcknowledgeable', () => {
  const ackable = (id: string) =>
    buildAlarm({ id, active: false, acknowledged: false })
  const active = (id: string) =>
    buildAlarm({ id, active: true, acknowledged: false })
  const acked = (id: string) =>
    buildAlarm({ id, active: false, acknowledged: true })

  it('returns the next acknowledgeable alarm after current', () => {
    const alarms = [ackable('a'), ackable('b'), ackable('c')]
    expect(findNextAcknowledgeable('a', alarms)).toBe('b')
  })

  it('skips active and already-acknowledged alarms', () => {
    const alarms = [ackable('a'), active('b'), acked('c'), ackable('d')]
    expect(findNextAcknowledgeable('a', alarms)).toBe('d')
  })

  it('wraps around to beginning of array', () => {
    const alarms = [ackable('a'), acked('b'), ackable('c')]
    expect(findNextAcknowledgeable('c', alarms)).toBe('a')
  })

  it('returns null when no other acknowledgeable alarms exist', () => {
    const alarms = [ackable('a'), active('b'), acked('c')]
    expect(findNextAcknowledgeable('a', alarms)).toBeNull()
  })

  it('returns null when currentId is not found in array', () => {
    const alarms = [ackable('a'), ackable('b')]
    expect(findNextAcknowledgeable('z', alarms)).toBeNull()
  })

  it('returns null for single-element array (only current alarm)', () => {
    const alarms = [ackable('a')]
    expect(findNextAcknowledgeable('a', alarms)).toBeNull()
  })

  it('returns null for empty array', () => {
    expect(findNextAcknowledgeable('a', [])).toBeNull()
  })

  it('handles array where all alarms are active (awaiting RTN)', () => {
    const alarms = [active('a'), active('b'), active('c')]
    expect(findNextAcknowledgeable('a', alarms)).toBeNull()
  })

  it('handles array where all other alarms are acknowledged', () => {
    const alarms = [ackable('a'), acked('b'), acked('c')]
    expect(findNextAcknowledgeable('a', alarms)).toBeNull()
  })
})

describe('alarmRecovery', () => {
  it('classifies terminal faults as requiring service', () => {
    expect(alarmRecovery('bus_fault' as AlarmType)).toBe('service')
    expect(alarmRecovery('sensor_failure' as AlarmType)).toBe('service')
  })

  it('classifies recoverable faults as self-clearing', () => {
    expect(alarmRecovery('high_temperature' as AlarmType)).toBe('self-clearing')
    expect(alarmRecovery('low_battery' as AlarmType)).toBe('self-clearing')
    expect(alarmRecovery('offline' as AlarmType)).toBe('self-clearing')
    expect(alarmRecovery('sensor_offline' as AlarmType)).toBe('self-clearing')
    expect(alarmRecovery('app_failure' as AlarmType)).toBe('self-clearing')
  })

  it('returns null for unclassified types', () => {
    expect(alarmRecovery('mystery' as AlarmType)).toBeNull()
  })
})

describe('alarmMiddleMetric', () => {
  it('prefers RTN time', () => {
    expect(alarmMiddleMetric(buildAlarm({ rtnAt: {} as Alarm['rtnAt'] }))).toBe(
      'rtn'
    )
  })

  it('shows trip count when re-triggered', () => {
    expect(alarmMiddleMetric(buildAlarm({ occurrenceCount: 3 }))).toBe('trips')
  })

  it('shows duration for a singly-active alarm', () => {
    expect(alarmMiddleMetric(buildAlarm({ active: true, duration: 120 }))).toBe(
      'duration'
    )
  })

  it('shows acknowledged time when acked and inactive', () => {
    expect(
      alarmMiddleMetric(
        buildAlarm({
          active: false,
          acknowledgedAt: {} as Alarm['acknowledgedAt'],
        })
      )
    ).toBe('ack')
  })
})

describe('alarmDurationSeconds', () => {
  it("takes the gateway's duration for an active alarm", () => {
    expect(
      alarmDurationSeconds(buildAlarm({ active: true, duration: 120 }))
    ).toBe(120)
  })

  it('measures a returned alarm from its start to its return to normal', () => {
    const alarm = buildAlarm({
      duration: null,
      timestamp: new Timestamp('2026-11-16T10:31:42Z'),
      rtnAt: new Timestamp('2026-11-16T10:33:10Z'),
    })
    expect(alarmDurationSeconds(alarm)).toBe(88)
  })

  it('has none for an alarm with neither', () => {
    expect(
      alarmDurationSeconds(buildAlarm({ duration: null, rtnAt: null }))
    ).toBeNull()
  })
})

describe('formatAlarmValue', () => {
  const fahrenheit = makeStaticFormatter('F')
  afterEach(() => clearAlarmDetail())

  it('reads a temperature as a reading, with the offset, by default', () => {
    const alarm = buildAlarm({ thresholdUnit: '°C' })
    expect(formatAlarmValue(alarm, 10, '°C', fahrenheit)).toBe('50.0°F')
  })

  it('reads it as a difference, with no offset, when a pack says the values are differences', () => {
    registerAlarmDetail('gap', { valuesAreDifferences: () => true })
    const alarm = { ...buildAlarm({ thresholdUnit: '°C' }), liveValue: 10 }
    expect(formatAlarmValue(alarm, 10, '°C', fahrenheit)).toBe('18.0°F')
    expect(formatAlarmLiveValue(alarm, fahrenheit)).toBe('18.0°F')
  })
})
