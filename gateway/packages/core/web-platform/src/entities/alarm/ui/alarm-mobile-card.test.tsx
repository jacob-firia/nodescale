// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * AlarmMobileCard — the phone card's way in from the keyboard.
 *
 * The card holds the device link, so it cannot itself be a button: a link
 * inside a button is nested interactive content, which a screen reader cannot
 * reach (axe `nested-interactive`). The chevron is the named button instead.
 */

import { describe, it, expect, afterEach } from 'vitest'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import {
  renderWithProviders,
  screen,
  cleanup,
  axe,
} from '@iot/web-platform/shared/test-utils'
import type { AlarmDetail as Alarm } from '@iot/web-platform/shared/api/generated/types.gen'
import { Timestamp } from '@iot/web-platform/shared/lib'
import { AlarmMobileCard } from './alarm-mobile-card'

afterEach(cleanup)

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

/** The card as the table composes it with `cardOwnsControls`: a click-only row. */
function renderInRow(onOpen: () => void) {
  let rowClicks = 0
  renderWithProviders(
    <MemoryRouter>
      {/* eslint-disable-next-line jsx-a11y/no-static-element-interactions,jsx-a11y/click-events-have-key-events --
          deliberate replica of DataTableMobile's cardOwnsControls row */}
      <div onClick={() => (rowClicks += 1)}>
        <AlarmMobileCard alarm={makeAlarm()} onOpen={onOpen} />
      </div>
    </MemoryRouter>
  )
  return () => rowClicks
}

describe('AlarmMobileCard', () => {
  it('opens the alarm from a named button, once', async () => {
    let opened = 0
    const rowClicks = renderInRow(() => (opened += 1))
    await userEvent.click(
      screen.getByRole('button', { name: 'Open the alarm on Node Alpha' })
    )
    expect(opened).toBe(1)
    expect(rowClicks()).toBe(0)
  })

  it('opens the alarm from the keyboard', async () => {
    let opened = 0
    renderInRow(() => (opened += 1))
    screen
      .getByRole('button', { name: 'Open the alarm on Node Alpha' })
      .focus()
    await userEvent.keyboard('{Enter}')
    expect(opened).toBe(1)
  })

  it('holds the device link and its button with no nested interactive content', async () => {
    const { container } = renderWithProviders(
      <MemoryRouter>
        <AlarmMobileCard alarm={makeAlarm()} onOpen={() => {}} />
      </MemoryRouter>
    )
    expect(screen.getByRole('link', { name: /Node Alpha/ })).toBeTruthy()
    // axe throws on any violation, nested-interactive among them.
    await axe(container)
  })

  it('adds a generated why line under a record that has only its label', () => {
    renderWithProviders(
      <MemoryRouter>
        <AlarmMobileCard alarm={makeAlarm()} onOpen={() => {}} />
      </MemoryRouter>
    )
    expect(screen.getByText('Temperature exceeded threshold')).toBeTruthy()
    expect(screen.getAllByText(/threshold/i)).toHaveLength(2)
  })

  it("shows a kind's own sentence once, with no generated line under it", () => {
    const message = 'Air temperature above the 8.0°C threshold'
    renderWithProviders(
      <MemoryRouter>
        <AlarmMobileCard
          alarm={{ ...makeAlarm({ message }), messageFromKind: true }}
          onOpen={() => {}}
        />
      </MemoryRouter>
    )
    expect(screen.getByText(message)).toBeTruthy()
    expect(screen.getAllByText(/threshold/i)).toHaveLength(1)
  })
})
