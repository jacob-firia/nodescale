// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * AlarmDetailContent — a threshold alarm's detail as every product shows it
 * without a pack's additions: the alarm's sensor, its trip and return levels
 * and its value as the alarm's kind reads it, and nothing a pack's rule format
 * would add (those are `alarm-detail-content.reference.test.tsx`'s).
 */

import { describe, it, expect, afterEach } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import {
  renderWithProviders,
  screen,
  cleanup,
} from '@iot/web-platform/shared/test-utils'
import { Timestamp } from '@iot/web-platform/shared/lib'
import { useUnitsStore, DEFAULT_UNITS } from '@iot/web-platform/app/stores'
import type { KindWordedAlarm } from '../model/alarm.rules'
import { AlarmDetailContent } from './alarm-detail-content'

afterEach(() => {
  cleanup()
  useUnitsStore.getState().setUnits(DEFAULT_UNITS)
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

describe('AlarmDetailContent', () => {
  it('shows a threshold alarm generically without a pack', () => {
    renderDetail(makeAlarm())

    expect(rowValue('Sensor')).toContain('Probe 1')
    expect(screen.getByText('Threshold')).toBeTruthy()
    expect(screen.getByText('RTN Threshold')).toBeTruthy()
    expect(screen.queryByText('Type')).toBeNull()
    expect(rowValue('Current Value')).toBe('Current Value-')
  })

  it("shows the alarm's value as its kind reads it", () => {
    renderDetail(makeAlarm({ liveValue: 12.5 }))

    expect(rowValue('Current Value')).toBe('Current Value12.5°C')
  })

  it("shows the trip and return levels in the threshold's served unit", () => {
    useUnitsStore
      .getState()
      .setUnits({ ...DEFAULT_UNITS, temperatureUnit: 'F' })
    renderDetail(
      makeAlarm({
        threshold: 80,
        thresholdRtn: 75,
        thresholdUnit: '%RH',
        tripValue: 86.5,
      })
    )

    expect(rowValue('Threshold')).toBe('Threshold80.0 %RH')
    expect(rowValue('RTN Threshold')).toBe('RTN Threshold75.0 %RH')
    expect(
      screen.getByText('Probe 1 reached 86.5 %RH (threshold: 80.0 %RH)')
    ).toBeTruthy()
  })

  it('shows levels in degrees Celsius in the site temperature unit', () => {
    useUnitsStore
      .getState()
      .setUnits({ ...DEFAULT_UNITS, temperatureUnit: 'F' })
    renderDetail(makeAlarm())

    expect(rowValue('Threshold')).toBe('Threshold104.0°F')
    expect(rowValue('RTN Threshold')).toBe('RTN Threshold100.4°F')
  })

  it("shows the alarm's value now in the threshold's served unit", () => {
    useUnitsStore
      .getState()
      .setUnits({ ...DEFAULT_UNITS, temperatureUnit: 'F' })
    renderDetail(
      makeAlarm({ threshold: 80, thresholdUnit: '%RH', liveValue: 83.2 })
    )

    expect(rowValue('Current Value')).toBe('Current Value83.2 %RH')
  })

  it("shows the alarm's value now in the unit its kind names", () => {
    renderDetail(
      makeAlarm({ thresholdUnit: null, liveValue: 3.3, liveValueUnit: 'V' })
    )

    expect(rowValue('Current Value')).toBe('Current Value3.3 V')
  })

  it("shows the alarm's value now in degrees Celsius in the site temperature unit", () => {
    useUnitsStore
      .getState()
      .setUnits({ ...DEFAULT_UNITS, temperatureUnit: 'F' })
    renderDetail(makeAlarm({ liveValue: 40 }))

    expect(rowValue('Current Value')).toBe('Current Value104.0°F')
  })

  it("shows the alarm's value now as a bare number when it has no unit", () => {
    renderDetail(makeAlarm({ thresholdUnit: null, liveValue: 7 }))

    expect(rowValue('Current Value')).toBe('Current Value7.0')
  })
})
