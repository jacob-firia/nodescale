// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { test, expect, vi } from 'vitest'
import { render } from 'vitest-browser-react'
import { TestProviders } from '@iot/web-platform/shared/test-utils/browser'
import { AlarmAcknowledgeButton } from './acknowledge-alarm-alarm-acknowledge-button'
import type { AlarmDetail as Alarm } from '@iot/web-platform/shared/api/generated/types.gen'
import { Timestamp } from '@iot/web-platform/shared/lib'

function makeAlarm(overrides: Partial<Alarm> = {}): Alarm {
  return {
    id: 'alarm-1',
    alarmId: 1,
    nodeId: 'wp-1',
    nodeName: 'Node 1',
    macAddress: 'AA:BB:CC:DD:EE:01',
    deviceType: 'env_sensor',
    type: 'high_temperature',
    message: 'Temperature exceeded threshold',
    timestamp: new Timestamp('2024-01-15T10:00:00Z'),
    acknowledged: false,
    sensorId: 0,
    sensorValue: 95,
    threshold: 85,
    location: { building: null, floor: null, zone: null, room: null },
    duration: 300,
    active: true,
    severity: 'warning',
    rtnAt: null,
    acknowledgedAt: null,
    acknowledgedBy: null,
    sensorName: 'Probe 1',
    description: null,
    thresholdRtn: null,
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

test('dimensions are stable across awaiting-rtn, acknowledge, pending, and acknowledged states', async () => {
  const noop = vi.fn()

  // State 1: active alarm (awaiting RTN) — button is disabled outline
  const activeAlarm = makeAlarm({
    active: true,
    acknowledged: false,
    rtnAt: null,
  })
  const screen = await render(
    <div style={{ width: '300px' }}>
      <AlarmAcknowledgeButton
        alarm={activeAlarm}
        onAcknowledge={noop}
        isPending={false}
      />
    </div>,
    { wrapper: TestProviders }
  )
  const el = screen.container.firstElementChild!
  const awaitingRect = el.getBoundingClientRect()
  const baseWidth = awaitingRect.width
  const baseHeight = awaitingRect.height

  // State 2: RTN'd alarm (not yet acknowledged) — primary button enabled
  const rtnAlarm = makeAlarm({
    active: false,
    acknowledged: false,
    rtnAt: new Timestamp('2024-01-15T10:05:00Z'),
  })
  await screen.rerender(
    <div style={{ width: '300px' }}>
      <AlarmAcknowledgeButton
        alarm={rtnAlarm}
        onAcknowledge={noop}
        isPending={false}
      />
    </div>
  )
  const acknowledgeRect = el.getBoundingClientRect()
  expect(acknowledgeRect.width).toBe(baseWidth)
  expect(acknowledgeRect.height).toBe(baseHeight)

  // State 3: RTN'd alarm, pending acknowledgement — loading state
  await screen.rerender(
    <div style={{ width: '300px' }}>
      <AlarmAcknowledgeButton
        alarm={rtnAlarm}
        onAcknowledge={noop}
        isPending={true}
      />
    </div>
  )
  const pendingRect = el.getBoundingClientRect()
  expect(pendingRect.width).toBe(baseWidth)
  expect(pendingRect.height).toBe(baseHeight)

  // State 4: acknowledged alarm — success outline button
  const acknowledgedAlarm = makeAlarm({
    active: false,
    acknowledged: true,
    rtnAt: new Timestamp('2024-01-15T10:05:00Z'),
    acknowledgedAt: new Timestamp('2024-01-15T10:06:00Z'),
    acknowledgedBy: 'admin',
  })
  await screen.rerender(
    <div style={{ width: '300px' }}>
      <AlarmAcknowledgeButton
        alarm={acknowledgedAlarm}
        onAcknowledge={noop}
        isPending={false}
      />
    </div>
  )
  const acknowledgedRect = el.getBoundingClientRect()
  expect(acknowledgedRect.width).toBe(baseWidth)
  expect(acknowledgedRect.height).toBe(baseHeight)
})
