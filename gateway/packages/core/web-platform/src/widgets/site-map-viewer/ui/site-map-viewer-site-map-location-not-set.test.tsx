// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The site map at a site whose location was never set.
 *
 * There is no gateway on the map, so the map says why ("Location not set")
 * rather than leaving the operator to wonder where the gateway went, and the
 * layers drawer's "Center on gateway" tool, which would have nowhere to go,
 * is not shown.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import userEvent from '@testing-library/user-event'
import {
  cleanup,
  renderWithProviders,
  screen,
} from '../../../shared/test-utils/render'
import { useSiteMapStore } from '../api/site-map.store'

let settings: { locationSet: boolean } | undefined

vi.mock('../../../entities/settings/api/settings.queries', () => ({
  useGatewaySettings: () => ({ data: settings }),
}))

const { SiteMapLocationNotSet } =
  await import('./site-map-viewer-site-map-location-not-set')
const { MapControls } = await import('./site-map-viewer-site-map-controls')

beforeEach(() => {
  useSiteMapStore.getState().reset()
  settings = { locationSet: false }
})

afterEach(cleanup)

describe('SiteMapLocationNotSet', () => {
  it('says "Location not set" at an unlocated site', () => {
    renderWithProviders(<SiteMapLocationNotSet />)

    expect(screen.getByText('Location not set')).toBeInTheDocument()
  })

  it('says nothing at a located site', () => {
    settings = { locationSet: true }
    renderWithProviders(<SiteMapLocationNotSet />)

    expect(screen.queryByText('Location not set')).not.toBeInTheDocument()
  })

  it('says nothing before the settings are known', () => {
    settings = undefined
    renderWithProviders(<SiteMapLocationNotSet />)

    expect(screen.queryByText('Location not set')).not.toBeInTheDocument()
  })
})

describe('MapControls', () => {
  async function openLayers(): Promise<void> {
    await userEvent.click(screen.getByRole('button', { name: 'Map layers' }))
    await screen.findByRole('dialog', { name: 'Map layers' })
  }

  it('offers no "Center on gateway" when there is no gateway', async () => {
    useSiteMapStore.getState().setNoGateway(null)
    renderWithProviders(<MapControls />)
    await openLayers()

    expect(
      screen.queryByRole('button', { name: 'Center on gateway' })
    ).not.toBeInTheDocument()
  })

  it('offers "Center on gateway" at a located site', async () => {
    useSiteMapStore.getState().setGateway({ lat: 40.1, lng: -40.02 })
    renderWithProviders(<MapControls />)
    await openLayers()

    expect(
      screen.getByRole('button', { name: 'Center on gateway' })
    ).toBeInTheDocument()
  })
})
