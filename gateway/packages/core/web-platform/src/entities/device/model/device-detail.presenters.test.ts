// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, test, expect, afterEach } from 'vitest'
import {
  toRecentAlarmsSectionViewModel,
  toSensorBorderColorViewModel,
  toSensorLabelViewModel,
} from './device-detail.presenters'
import {
  buildDeviceDetailAlarmEntry,
  buildDeviceDetailSensorEntry,
} from './device-detail.builders'
import { Timestamp } from '../../../shared/lib/timestamp'
import { composeWebPack } from '../../../app/compose-web-pack'
import { clearSensorChannelLabels } from '../../../shared/lib/sensor-channel-label-slots'

// ─── toRecentAlarmsSectionViewModel ──────────────────────────────────────────

describe('toRecentAlarmsSectionViewModel', () => {
  test('empty alarm list returns hasAlarms false and zero counts', () => {
    const vm = toRecentAlarmsSectionViewModel([])
    expect(vm.hasAlarms).toBe(false)
    expect(vm.unacknowledgedCount).toBe(0)
    expect(vm.acknowledgedCount).toBe(0)
    expect(vm.recentAlarms).toHaveLength(0)
    expect(vm.hasMoreAlarms).toBe(false)
    expect(vm.moreAlarmCount).toBe(0)
  })

  test('inactive alarms are excluded', () => {
    const alarms = [buildDeviceDetailAlarmEntry({ active: false })]
    const vm = toRecentAlarmsSectionViewModel(alarms)
    expect(vm.hasAlarms).toBe(false)
    expect(vm.unacknowledgedCount).toBe(0)
  })

  test('active unacknowledged alarm increments unacknowledgedCount', () => {
    const alarms = [
      buildDeviceDetailAlarmEntry({ active: true, acknowledged: false }),
    ]
    const vm = toRecentAlarmsSectionViewModel(alarms)
    expect(vm.hasAlarms).toBe(true)
    expect(vm.unacknowledgedCount).toBe(1)
    expect(vm.acknowledgedCount).toBe(0)
  })

  test('active acknowledged alarm increments acknowledgedCount only', () => {
    const alarms = [
      buildDeviceDetailAlarmEntry({ active: true, acknowledged: true }),
    ]
    const vm = toRecentAlarmsSectionViewModel(alarms)
    expect(vm.hasAlarms).toBe(true)
    expect(vm.unacknowledgedCount).toBe(0)
    expect(vm.acknowledgedCount).toBe(1)
  })

  test('recentAlarms are sorted newest-first', () => {
    const alarms = [
      buildDeviceDetailAlarmEntry({
        id: 'a1',
        timestamp: new Timestamp('2024-01-01T00:00:00Z'),
      }),
      buildDeviceDetailAlarmEntry({
        id: 'a3',
        timestamp: new Timestamp('2024-01-03T00:00:00Z'),
      }),
      buildDeviceDetailAlarmEntry({
        id: 'a2',
        timestamp: new Timestamp('2024-01-02T00:00:00Z'),
      }),
    ]
    const vm = toRecentAlarmsSectionViewModel(alarms)
    expect(vm.recentAlarms.map(a => a.id)).toEqual(['a3', 'a2', 'a1'])
  })

  test('recentAlarms is capped at 3 items', () => {
    const alarms = Array.from({ length: 5 }, (_, i) =>
      buildDeviceDetailAlarmEntry({
        id: `a${i}`,
        timestamp: new Timestamp(`2024-01-0${i + 1}T00:00:00Z`),
      })
    )
    const vm = toRecentAlarmsSectionViewModel(alarms)
    expect(vm.recentAlarms).toHaveLength(3)
  })

  test('hasMoreAlarms is true when more than 3 active alarms', () => {
    const alarms = Array.from({ length: 4 }, (_, i) =>
      buildDeviceDetailAlarmEntry({ id: `a${i}` })
    )
    const vm = toRecentAlarmsSectionViewModel(alarms)
    expect(vm.hasMoreAlarms).toBe(true)
    expect(vm.moreAlarmCount).toBe(1)
  })

  test('hasMoreAlarms is false when exactly 3 active alarms', () => {
    const alarms = Array.from({ length: 3 }, (_, i) =>
      buildDeviceDetailAlarmEntry({ id: `a${i}` })
    )
    const vm = toRecentAlarmsSectionViewModel(alarms)
    expect(vm.hasMoreAlarms).toBe(false)
    expect(vm.moreAlarmCount).toBe(0)
  })

  test('moreAlarmCount is 0 when fewer than 3 active alarms', () => {
    const alarms = [buildDeviceDetailAlarmEntry()]
    const vm = toRecentAlarmsSectionViewModel(alarms)
    expect(vm.moreAlarmCount).toBe(0)
  })

  test('inactive alarms are not counted or shown', () => {
    const alarms = [
      buildDeviceDetailAlarmEntry({ active: true }),
      buildDeviceDetailAlarmEntry({ active: false }),
    ]
    const vm = toRecentAlarmsSectionViewModel(alarms)
    expect(vm.unacknowledgedCount).toBe(1)
    expect(vm.recentAlarms).toHaveLength(1)
  })
})

// ─── toSensorBorderColorViewModel ─────────────────────────────────────────────────────

describe('toSensorBorderColorViewModel', () => {
  test('returns default border when not alarming', () => {
    const sensor = buildDeviceDetailSensorEntry({ alarming: false })
    expect(toSensorBorderColorViewModel(sensor)).toBe(
      'var(--mantine-color-default-border)'
    )
  })

  test('returns default border when alarming but alarmState is null', () => {
    const sensor = buildDeviceDetailSensorEntry({
      alarming: true,
      alarmState: null,
    })
    expect(toSensorBorderColorViewModel(sensor)).toBe(
      'var(--mantine-color-default-border)'
    )
  })

  test('returns critical color for active alarm state', () => {
    const sensor = buildDeviceDetailSensorEntry({
      alarming: true,
      alarmState: 'active',
    })
    expect(toSensorBorderColorViewModel(sensor)).toBe(
      'var(--mantine-color-thermal-critical-5)'
    )
  })

  test('returns warning color for acknowledged alarm state', () => {
    const sensor = buildDeviceDetailSensorEntry({
      alarming: true,
      alarmState: 'acknowledged',
    })
    expect(toSensorBorderColorViewModel(sensor)).toBe(
      'var(--mantine-color-thermal-warning-5)'
    )
  })

  test('returns caution color for other alarm states', () => {
    const sensor = buildDeviceDetailSensorEntry({
      alarming: true,
      alarmState: 'cleared',
    })
    expect(toSensorBorderColorViewModel(sensor)).toBe(
      'var(--mantine-color-thermal-caution-5)'
    )
  })
})

// ─── toSensorLabelViewModel ───────────────────────────────────────────────────────────

describe('toSensorLabelViewModel', () => {
  const sensors = [
    buildDeviceDetailSensorEntry({ id: 1, pcbLabel: 'A1' }),
    buildDeviceDetailSensorEntry({ id: 2, pcbLabel: 'B3' }),
  ]

  test('returns null when sensorId is null', () => {
    expect(toSensorLabelViewModel(null, sensors)).toBe(null)
  })

  test('returns null when sensorId is undefined', () => {
    expect(toSensorLabelViewModel(undefined, sensors)).toBe(null)
  })

  test('returns pcbLabel when sensor is found', () => {
    expect(toSensorLabelViewModel(1, sensors)).toBe('A1')
    expect(toSensorLabelViewModel(2, sensors)).toBe('B3')
  })

  test('returns CH fallback when sensor is not found', () => {
    expect(toSensorLabelViewModel(99, sensors)).toBe('CH99')
  })
})

describe('toSensorLabelViewModel with a pack that names channels', () => {
  // A made-up board: channels 0-3 printed P1-P4.
  const probePack = {
    id: 'probe',
    sensorChannelLabel: (channelId: number) =>
      channelId >= 0 && channelId < 4 ? `P${channelId + 1}` : undefined,
  }

  afterEach(clearSensorChannelLabels)

  test('names a channel the device list does not have', () => {
    composeWebPack(probePack)
    expect(toSensorLabelViewModel(2)).toBe('P3')
  })

  test('the device list still wins over the pack', () => {
    composeWebPack(probePack)
    const sensors = [buildDeviceDetailSensorEntry({ id: 2, pcbLabel: 'Inlet' })]
    expect(toSensorLabelViewModel(2, sensors)).toBe('Inlet')
  })

  test('a channel the pack does not name keeps the CH fallback', () => {
    composeWebPack(probePack)
    expect(toSensorLabelViewModel(7)).toBe('CH7')
  })

  test('no pack registered: CH fallback', () => {
    expect(toSensorLabelViewModel(2)).toBe('CH2')
  })
})
