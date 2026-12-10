// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * AlarmDetailContent with a pack's additions (`WebPack.alarmDetail`), which
 * a product composes for alarms that carry more than one reading against a
 * trip and a return level: the pack's cards, rows, sensor reading and value
 * join the generic detail in place.
 */

import { describe, it, expect, afterEach } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import {
  renderWithProviders,
  screen,
  cleanup,
} from '@iot/web-platform/shared/test-utils'
import { Timestamp } from '@iot/web-platform/shared/lib'
import {
  clearAlarmDetail,
  registerAlarmDetail,
} from '../../../shared/ui/alarm-detail-slots'
import type { KindWordedAlarm } from '../model/alarm.rules'
import { AlarmDetailContent } from './alarm-detail-content'

afterEach(() => {
  cleanup()
  clearAlarmDetail()
})

function makeAlarm(overrides: Partial<KindWordedAlarm> = {}): KindWordedAlarm {
  return {
    id: 'alarm-1',
    alarmId: 1,
    nodeId: 'wp-1',
    nodeName: 'Node Alpha',
    macAddress: 'AA:BB:CC:DD:EE:01',
    deviceType: 'env_sensor',
    type: 'high_temperature',
    message: 'Temperature exceeded threshold',
    timestamp: new Timestamp('2024-01-15T10:00:00Z'),
    acknowledged: false,
    sensorId: 0,
    sensorValue: 41,
    threshold: 40,
    thresholdRtn: 38,
    thresholdUnit: '°C',
    location: { building: null, floor: null, zone: null, room: null },
    duration: 300,
    active: true,
    severity: 'warning',
    rtnAt: null,
    acknowledgedAt: null,
    acknowledgedBy: null,
    sensorName: 'Probe 1',
    description: null,
    causality: 'threshold',
    hasSensorError: false,
    sensorErrors: [],
    tripValue: 41,
    tripAt: new Timestamp('2024-01-15T10:00:00Z'),
    occurrenceCount: 1,
    previousRtnAt: null,
    ...overrides,
  } as KindWordedAlarm
}

function renderDetail(alarm: KindWordedAlarm) {
  renderWithProviders(
    <MemoryRouter>
      <AlarmDetailContent alarm={alarm} />
    </MemoryRouter>
  )
}

/** The value beside a row's label. */
function rowValue(label: string): string | null | undefined {
  return screen.getByText(label).parentElement?.textContent
}

describe('AlarmDetailContent — with a pack', () => {
  it("adds a pack's card, rows, sensor reading and value", () => {
    registerAlarmDetail('gauge', {
      cards: [() => <p>Gauge card</p>],
      sensorDisplay: () => 'Probe 1 and Probe 2',
      identityRows: () => [{ label: 'Rule', value: 'Two gauges' }],
      thresholdRows: (_alarm, format) => [
        { label: 'Step', value: format.value(2, '°C') },
      ],
      liveValue: () => 39,
    })

    renderDetail(makeAlarm())

    expect(screen.getByText('Gauge card')).toBeTruthy()
    expect(rowValue('Sensor')).toContain('Probe 1 and Probe 2')
    expect(rowValue('Rule')).toContain('Two gauges')
    expect(rowValue('Step')).toContain('2')
    expect(rowValue('Current Value')).toContain('39')
  })

  it("labels the alarm's value now as a pack names it", () => {
    registerAlarmDetail('gauge', {
      liveValue: () => 39,
      liveValueLabel: () => 'Current Temp',
    })

    renderDetail(makeAlarm())

    expect(rowValue('Current Temp')).toContain('39')
    expect(screen.queryByText('Current Value')).toBeNull()
  })

  it("shows the threshold block for a pack's rows when the alarm has no threshold", () => {
    registerAlarmDetail('gauge', {
      thresholdRows: () => [{ label: 'Step', value: '2/min' }],
    })

    renderDetail(makeAlarm({ threshold: null }))

    expect(rowValue('Step')).toContain('2/min')
    expect(screen.queryByText('Threshold')).toBeNull()
  })
})
