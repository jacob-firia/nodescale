// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DeviceCard — mobile Identify affordance.
 *
 * The `identify` column is `showInCard: false`, so the mobile card carries an
 * Identify control of its own, or a phone would have none. Commissioning is
 * done from a phone (a laptop in
 * the dust/sun isn't practical), so the card must carry the control.
 */

import { describe, it, expect, afterEach, vi } from 'vitest'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { renderWithProviders, screen, cleanup, within } from '@iot/web-platform/shared/test-utils'
import { axe } from '@iot/web-platform/shared/test-utils'
import type { NodeSummary } from '@iot/web-platform/shared/api'
import { DeviceCard } from './asset-list-assets-device-card'

afterEach(cleanup)

/** The Identify control's sync hook reads the router, so the card needs one. */
function renderCard(device: NodeSummary) {
  return renderWithProviders(
    <MemoryRouter>
      <DeviceCard device={device} />
    </MemoryRouter>
  )
}

/**
 * The card as `DataTableMobile` composes it once `cardOwnsControls` is set: a
 * tappable row that deliberately does *not* carry `role="button"`, because a
 * real `<button>` inside one is nested interactive content (axe
 * `nested-interactive`) and the row's subtree-computed name would swallow the
 * control's label. Keyboard access moves to the card's own name control.
 */
function renderCardInClickableRow(
  device: NodeSummary,
  onOpen: () => void = () => {}
) {
  return renderWithProviders(
    <MemoryRouter>
      {/* eslint-disable-next-line jsx-a11y/no-static-element-interactions --
          deliberate replica of DataTableMobile's cardOwnsControls row: a
          click-only wrapper with NO widget role is the contract under test */}
      <div onClick={() => {}}>
        <DeviceCard device={device} onOpen={onOpen} />
      </div>
    </MemoryRouter>
  )
}

function makeDevice(overrides: Partial<NodeSummary> = {}): NodeSummary {
  return {
    id: 'wp-1',
    name: 'R1-3',
    online: true,
    // Required by the BE contract; the card's StatusIndicator keys its palette
    // off it, so a fixture without one is not a device the API could return.
    nodeStatus: 'online',
    activeAlarmCount: 0,
    hasUnacknowledged: false,
    doId: false,
    ...overrides,
  } as NodeSummary
}

describe('DeviceCard identify control', () => {
  it('renders an Identify control on the card', () => {
    renderCard(makeDevice())

    expect(
      screen.getByRole('button', { name: /identify/i })
    ).toBeInTheDocument()
  })

  it('reflects the active identify state', () => {
    renderCard(makeDevice({ doId: true }))

    const button = screen.getByRole('button', { name: /identify/i })
    expect(button).toHaveAttribute('aria-pressed', 'true')
  })

  it('disables the control for an offline device', () => {
    renderCard(makeDevice({ online: false }))

    expect(screen.getByRole('button', { name: /identify/i })).toBeDisabled()
  })

  it('has no nested interactive controls in the row composition', async () => {
    const { container } = renderCardInClickableRow(makeDevice())

    // Exactly one control answers to "Identify Device". Before the row dropped
    // `role="button"`, this matched two — the control and the row, whose name is
    // computed from its subtree — and threw on the ambiguity.
    expect(
      screen.getByRole('button', { name: /identify device/i })
    ).toBeInTheDocument()

    // The axe check is the point of this test: it fails with
    // `nested-interactive` if a control is ever put back inside a widget-role
    // container.
    await axe(container)
  })

  it('opens the row from the name so keyboard users keep a way in', async () => {
    const onOpen = vi.fn()
    renderCardInClickableRow(makeDevice({ name: 'R1-3' }), onOpen)
    const user = userEvent.setup()

    // Dropping the row's button role costs keyboard row-activation, so the card
    // has to provide its own. The name is that control.
    const nameControl = screen.getByRole('button', { name: 'R1-3' })
    await user.click(nameControl)

    expect(onOpen).toHaveBeenCalledTimes(1)
  })
})

describe('DeviceCard battery', () => {
  it('draws the battery by default', () => {
    renderCard(makeDevice({ batterySoc: 84 } as Partial<NodeSummary>))
    expect(screen.getByText('84%')).toBeInTheDocument()
  })

  it('leaves the battery out where the list shows no battery, with Identify beside the primary value', () => {
    renderWithProviders(
      <MemoryRouter>
        <DeviceCard
          device={makeDevice({ batterySoc: 84 } as Partial<NodeSummary>)}
          showBattery={false}
        />
      </MemoryRouter>
    )
    expect(screen.queryByText('84%')).not.toBeInTheDocument()
    expect(
      within(screen.getByTestId('device-card-vitals')).getByRole('button', {
        name: /identify/i,
      })
    ).toBeInTheDocument()
  })
})
