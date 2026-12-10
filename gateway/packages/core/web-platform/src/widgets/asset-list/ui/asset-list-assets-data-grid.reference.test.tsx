// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The device list's Setup word. With no labels (the default) a pending node's
 * pill and card say "Pending"; under the Setup labels, which the list
 * container provides when `showSetupStatus` is on, both say "Setup", and so
 * does what a screen reader hears.
 */

import { describe, it, expect, afterEach } from 'vitest'
import type { ReactElement } from 'react'
import {
  renderWithProviders,
  screen,
  cleanup,
} from '@iot/web-platform/shared/test-utils'
import { NodeStatusBadge } from './asset-list-assets-data-grid'
import { StatusIndicator } from './asset-list-assets-status-indicator'
import {
  AssetStatusLabelsContext,
  SETUP_STATUS_LABELS,
} from './asset-list-status-labels.context'

afterEach(cleanup)

const PENDING = { nodeStatus: 'pending', hasUnacknowledged: false } as const

function withSetupLabels(ui: ReactElement): ReactElement {
  return (
    <AssetStatusLabelsContext.Provider value={SETUP_STATUS_LABELS}>
      {ui}
    </AssetStatusLabelsContext.Provider>
  )
}

describe('status words, Setup labels off (the default)', () => {
  it('calls a pending node Pending on its pill', () => {
    renderWithProviders(<NodeStatusBadge status="pending" />)
    expect(
      screen.getByRole('status', { name: 'Status: Pending' })
    ).toHaveTextContent('Pending')
  })

  it('calls a pending node Pending on its card', () => {
    renderWithProviders(<StatusIndicator device={PENDING} size="sm" />)
    expect(
      screen.getByRole('img', { name: 'Status: Pending' })
    ).toBeInTheDocument()
    expect(screen.getByText('Pending')).toBeInTheDocument()
  })
})

describe('status words, Setup labels on', () => {
  it('calls a pending node Setup on its pill', () => {
    renderWithProviders(
      withSetupLabels(<NodeStatusBadge status="pending" />)
    )
    expect(
      screen.getByRole('status', { name: 'Status: Setup' })
    ).toHaveTextContent('Setup')
  })

  it('calls a pending node Setup on its card', () => {
    renderWithProviders(
      withSetupLabels(<StatusIndicator device={PENDING} size="sm" />)
    )
    expect(
      screen.getByRole('img', { name: 'Status: Setup' })
    ).toBeInTheDocument()
    expect(screen.getByText('Setup')).toBeInTheDocument()
  })

  it('leaves every other status its word', () => {
    renderWithProviders(withSetupLabels(<NodeStatusBadge status="alarm" />))
    expect(
      screen.getByRole('status', { name: 'Status: Alarm' })
    ).toBeInTheDocument()
  })
})
