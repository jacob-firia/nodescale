// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { test, expect, vi } from 'vitest'
import { render } from 'vitest-browser-react'
import { TestProviders } from '@iot/web-platform/shared/test-utils/browser'
import type { AlarmDetail as Alarm } from '@iot/web-platform/shared/api/generated/types.gen'
import { Timestamp } from '@iot/web-platform/shared/lib'

vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom')
  return {
    ...actual,
    useNavigate: () => vi.fn(),
  }
})

const { AlarmDetailContent } = await import('./alarm-detail-content')

function makeAlarm(overrides: Partial<Alarm> = {}): Alarm {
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
    sensorValue: 95,
    threshold: 85,
    location: {
      building: 'Building A',
      floor: '2nd',
      zone: 'Zone 3',
      room: null,
    },
    duration: 300,
    active: true,
    severity: 'warning',
    rtnAt: null,
    acknowledgedAt: null,
    acknowledgedBy: null,
    sensorName: 'Probe 1',
    description: 'Probe 1 high limit',
    thresholdRtn: 80,
    thresholdUnit: '°C',
    causality: 'threshold',
    hasSensorError: false,
    sensorErrors: [],
    tripValue: 95,
    tripAt: new Timestamp('2024-01-15T10:00:00Z'),
    occurrenceCount: 1,
    previousRtnAt: null,
    ...overrides,
  }
}

test('dimensions are stable across null, populated, acknowledged, and re-triggered states', async () => {
  // State 1: null alarm — shows empty placeholder
  const screen = await render(
    <div style={{ width: '380px' }}>
      <AlarmDetailContent alarm={null} />
    </div>,
    { wrapper: TestProviders }
  )
  const el = screen.container.firstElementChild!
  const nullRect = el.getBoundingClientRect()
  const baseWidth = nullRect.width
  const baseHeight = nullRect.height

  // State 2: active populated alarm
  const activeAlarm = makeAlarm({ active: true, acknowledged: false })
  await screen.rerender(
    <div style={{ width: '380px' }}>
      <AlarmDetailContent alarm={activeAlarm} />
    </div>
  )
  const activeRect = el.getBoundingClientRect()
  expect(activeRect.width).toBe(baseWidth)

  // State 3: acknowledged alarm (shows acknowledged info section)
  const acknowledgedAlarm = makeAlarm({
    active: false,
    acknowledged: true,
    rtnAt: new Timestamp('2024-01-15T10:05:00Z'),
    acknowledgedAt: new Timestamp('2024-01-15T10:06:00Z'),
    acknowledgedBy: 'admin',
  })
  await screen.rerender(
    <div style={{ width: '380px' }}>
      <AlarmDetailContent alarm={acknowledgedAlarm} />
    </div>
  )
  const acknowledgedRect = el.getBoundingClientRect()
  expect(acknowledgedRect.width).toBe(baseWidth)

  // State 4: re-triggered alarm (occurrenceCount > 1 shows timeline)
  const retriggeredAlarm = makeAlarm({
    active: true,
    acknowledged: false,
    occurrenceCount: 3,
    previousRtnAt: new Timestamp('2024-01-15T09:50:00Z'),
  })
  await screen.rerender(
    <div style={{ width: '380px' }}>
      <AlarmDetailContent alarm={retriggeredAlarm} />
    </div>
  )
  const retriggeredRect = el.getBoundingClientRect()
  expect(retriggeredRect.width).toBe(baseWidth)

  // State 5: back to null — layout contracts back
  await screen.rerender(
    <div style={{ width: '380px' }}>
      <AlarmDetailContent alarm={null} />
    </div>
  )
  const backToNullRect = el.getBoundingClientRect()
  expect(backToNullRect.width).toBe(baseWidth)
  expect(backToNullRect.height).toBe(baseHeight)
})
