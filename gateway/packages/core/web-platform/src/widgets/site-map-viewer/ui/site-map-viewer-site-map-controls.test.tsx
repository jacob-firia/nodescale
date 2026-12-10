// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The map's layers button and drawer, against the real site-map store (jsdom).
 *
 * One button on the map; everything else is a labelled tile in the drawer it
 * opens. A toggle applies at once and leaves the drawer open; a tool closes
 * the drawer and acts.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import userEvent from '@testing-library/user-event'

import {
  cleanup,
  renderWithProviders,
  screen,
  waitFor,
} from '../../../shared/test-utils/render'
import { useSiteMapStore } from '../api/site-map.store'

const meshes = vi.hoisted(() => ({
  labels: null as ReadonlyMap<string, string> | null,
}))
vi.mock('../../../entities/mesh', async importOriginal => ({
  ...(await importOriginal<typeof import('../../../entities/mesh')>()),
  useMeshLabels: () => meshes.labels,
}))

const { MapControls } = await import('./site-map-viewer-site-map-controls')
const { MapTileLayersProvider } = await import(
  './site-map-viewer-site-map-tile-layers'
)

const BASE = { url: 'https://tiles.example/{z}/{x}/{y}.png', attribution: '' }

/** A product with street and satellite base layers. */
function withImagery(ui: React.ReactElement): React.ReactElement {
  return (
    <MapTileLayersProvider
      layers={{ street: { light: BASE, dark: BASE }, satellite: BASE }}
    >
      {ui}
    </MapTileLayersProvider>
  )
}

async function openLayers(): Promise<void> {
  await userEvent.click(screen.getByRole('button', { name: 'Map layers' }))
  await screen.findByRole('dialog', { name: 'Map layers' })
}

function tile(name: string): HTMLElement {
  return screen.getByRole('button', { name })
}

afterEach(cleanup)

beforeEach(() => {
  useSiteMapStore.getState().reset()
  meshes.labels = null
})

describe('MapControls', () => {
  it('puts the layers button and My location on the map, and no other control', () => {
    renderWithProviders(<MapControls onFitToFleet={vi.fn()} />)
    expect(
      screen.getAllByRole('button').map(b => b.getAttribute('aria-label'))
    ).toEqual(['Map layers', 'My location'])
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('shows nothing while another panel owns the screen', () => {
    renderWithProviders(<MapControls hidden />)
    expect(screen.queryByRole('button')).toBeNull()
  })

  it('greys My location until there is a fix to go to', () => {
    renderWithProviders(<MapControls />)
    expect(screen.getByRole('button', { name: 'My location' })).toBeDisabled()
  })

  it('names every layer and tool in the drawer', async () => {
    useSiteMapStore.getState().setGateway({ lat: 33.5, lng: -101.9 })
    renderWithProviders(withImagery(<MapControls onFitToFleet={vi.fn()} />))
    await openLayers()
    for (const name of [
      'Street',
      'Satellite',
      'Mesh links',
      'Asset tags',
      'Dot mode',
      'Filter devices',
      'Overlay image',
      'Center on gateway',
      'Fit to fleet',
    ]) {
      expect(tile(name)).toBeInTheDocument()
    }
    expect(screen.queryByRole('button', { name: 'All links' })).toBeNull()
  })

  it('offers no map type when the product supplies no base layers', async () => {
    renderWithProviders(<MapControls />)
    await openLayers()
    expect(screen.queryByRole('button', { name: 'Street' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Satellite' })).toBeNull()
    expect(tile('Mesh links')).toBeInTheDocument()
  })

  it('offers no map type for street layers without imagery', async () => {
    renderWithProviders(
      <MapTileLayersProvider layers={{ street: { light: BASE, dark: BASE } }}>
        <MapControls />
      </MapTileLayersProvider>
    )
    await openLayers()
    expect(screen.queryByRole('button', { name: 'Satellite' })).toBeNull()
  })

  it('applies a toggle at once and keeps the drawer open', async () => {
    renderWithProviders(withImagery(<MapControls />))
    await openLayers()

    await userEvent.click(tile('Dot mode'))
    expect(useSiteMapStore.getState().dotModeEnabled).toBe(true)
    expect(tile('Dot mode')).toHaveAttribute('aria-pressed', 'true')

    await userEvent.click(tile('Satellite'))
    expect(useSiteMapStore.getState().mapType).toBe('satellite')
    expect(tile('Street')).toHaveAttribute('aria-pressed', 'false')
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })

  it('gives each of two meshes its own tile, so either or both can be drawn', async () => {
    meshes.labels = new Map([
      ['subghz', 'Wi-SUN'],
      ['2p4ghz', 'Thread'],
    ])
    renderWithProviders(<MapControls />)
    await openLayers()
    expect(screen.queryByRole('button', { name: 'Mesh links' })).toBeNull()

    await userEvent.click(tile('Thread links'))
    expect(tile('Thread links')).toHaveAttribute('aria-pressed', 'true')
    expect(tile('Wi-SUN links')).toHaveAttribute('aria-pressed', 'false')

    await userEvent.click(tile('Wi-SUN links'))
    expect(tile('Wi-SUN links')).toHaveAttribute('aria-pressed', 'true')
    expect(tile('Thread links')).toHaveAttribute('aria-pressed', 'true')
  })

  it('closes the drawer before moving the map', async () => {
    const fit = vi.fn()
    renderWithProviders(<MapControls onFitToFleet={fit} />)
    await openLayers()

    await userEvent.click(tile('Fit to fleet'))
    expect(fit).toHaveBeenCalledOnce()
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })

  it('opens the filters in the drawer, with a way back and a reset', async () => {
    renderWithProviders(<MapControls />)
    await openLayers()
    expect(tile('Filter devices')).not.toHaveAttribute('data-active')

    await userEvent.click(tile('Filter devices'))
    expect(
      await screen.findByRole('dialog', { name: 'Filter devices' })
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Reset' })).toBeDisabled()

    useSiteMapStore.getState().setFilters({ status: 'alarm' })
    await userEvent.click(
      await screen.findByRole('button', { name: 'Back to map layers' })
    )
    // Filters hiding devices light the tile, as a toggle that is on.
    expect(tile('Filter devices')).toHaveAttribute('data-active', 'true')

    await userEvent.click(tile('Filter devices'))
    await userEvent.click(await screen.findByRole('button', { name: 'Reset' }))
    expect(useSiteMapStore.getState().filters).toEqual({
      connectivity: 'all',
      status: 'all',
    })
  })

  it('leaves out tools with nothing to act on', async () => {
    renderWithProviders(<MapControls />)
    await openLayers()
    expect(screen.queryByRole('button', { name: 'Fit to fleet' })).toBeNull()
    expect(
      screen.queryByRole('button', { name: 'Center on gateway' })
    ).toBeNull()
  })
})
