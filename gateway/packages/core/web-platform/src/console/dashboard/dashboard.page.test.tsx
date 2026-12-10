// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The dashboard draws the tiles the composed packs add, each in the region it
 * names, after the core's own; its Applications tab is there only while a
 * pack adds to it.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import {
  clearDashboardTiles,
  registerDashboardTile,
} from '../../shared/ui/dashboard-tile-slots'

import { stubApi } from '../test-utils/api-stub'
import { renderWithApp } from '../test-utils/render'
import { DashboardPage } from './dashboard.page'

afterEach(cleanup)

function Tile({ text }: { readonly text: string }) {
  return <p>{text}</p>
}

describe('the dashboard', () => {
  afterEach(() => {
    clearDashboardTiles()
    vi.unstubAllGlobals()
  })

  it("draws a pack's tile in its row, after the core's", async () => {
    stubApi({})
    registerDashboardTile({
      id: 'acme-kpi',
      region: 'kpi',
      component: () => <Tile text="Acme pumps" />,
    })
    renderWithApp(<DashboardPage />)

    const tile = await screen.findByText('Acme pumps')
    const active = await screen.findByText('Active Rollouts')
    expect(
      active.compareDocumentPosition(tile) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy()
  })

  it('has no Applications tab while no pack adds to it', async () => {
    stubApi({})
    renderWithApp(<DashboardPage />, { route: '/?tab=applications' })

    expect(await screen.findByRole('tab', { name: 'General' })).toBeInTheDocument()
    expect(screen.queryByRole('tab', { name: 'Applications' })).toBeNull()
    expect(await screen.findByText('Active Rollouts')).toBeInTheDocument()
  })

  it("shows a pack's application tile on the Applications tab", async () => {
    stubApi({})
    registerDashboardTile({
      id: 'acme-trend',
      region: 'applications',
      component: () => <Tile text="Acme trend" />,
    })
    renderWithApp(<DashboardPage />)

    expect(screen.queryByText('Acme trend')).toBeNull()
    await userEvent.click(screen.getByRole('tab', { name: 'Applications' }))
    expect(await screen.findByText('Acme trend')).toBeInTheDocument()
  })
})
