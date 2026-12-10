// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The map's base layer is the product's setting, and none by default (jsdom).
 *
 * With no layers the hook gives null and the map draws no tile layer, so the
 * console asks no host but the gateway for anything; with layers it picks one
 * by map type and theme, and every tile request names the console only by its
 * origin.
 */
import type { ReactNode } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { renderHook } from '@testing-library/react'

import { renderWithProviders } from '../../../shared/test-utils/render'
import {
  MapTileLayersProvider,
  TILE_REFERRER_POLICY,
  type MapTileLayers,
} from './site-map-viewer-site-map-tile-layers'
import { useMapTheme } from './site-map-viewer-site-map-use-map-theme'

const tileLayerProps = vi.hoisted(() => [] as Record<string, unknown>[])

const LIGHT = { url: 'https://tiles.example/light/{z}/{x}/{y}.png', attribution: 'light' }
const DARK = {
  url: 'https://tiles.example/dark/{z}/{x}/{y}.png',
  labelsUrl: 'https://tiles.example/labels/{z}/{x}/{y}.png',
  attribution: 'dark',
}
const IMAGERY = { url: 'https://tiles.example/sat/{z}/{x}/{y}.png', attribution: 'sat' }
const LAYERS: MapTileLayers = { street: { light: LIGHT, dark: DARK }, satellite: IMAGERY }

function wrapper(layers: MapTileLayers) {
  return ({ children }: { children: ReactNode }) => (
    <MapTileLayersProvider layers={layers}>{children}</MapTileLayersProvider>
  )
}

describe('useMapTheme', () => {
  it('gives null when the product supplies no layers', () => {
    const { result } = renderHook(() => useMapTheme('street', false))
    expect(result.current).toBeNull()
  })

  it('picks the street layer for the theme, and imagery for satellite', () => {
    const w = wrapper(LAYERS)
    expect(renderHook(() => useMapTheme('street', false), { wrapper: w }).result.current).toBe(LIGHT)
    expect(renderHook(() => useMapTheme('street', true), { wrapper: w }).result.current).toBe(DARK)
    expect(renderHook(() => useMapTheme('satellite', true), { wrapper: w }).result.current).toBe(IMAGERY)
  })

  it('falls back to the street layer for satellite when there is no imagery', () => {
    const w = wrapper({ street: { light: LIGHT, dark: DARK } })
    expect(renderHook(() => useMapTheme('satellite', false), { wrapper: w }).result.current).toBe(LIGHT)
  })
})

// ---- the map itself: tile layers drawn or not ---------------------------------

vi.mock('../api/site-map.store', () => ({
  useSiteMapStore: (selector: (s: Record<string, unknown>) => unknown) =>
    selector({
      gatewayReady: true,
      mapView: { center: { lat: 33.4, lng: -112.0 }, zoom: 12, bounds: null, animate: false },
      mapType: 'street',
      overlay: null,
      dotModeEnabled: false,
      gateway: null,
      originalOverlayBounds: null,
      updateViewportBounds: vi.fn(),
      setMapView: vi.fn(),
      userLocation: null,
      setUserLocation: vi.fn(),
    }),
}))

vi.mock('./site-map-viewer-leaflet', () => ({
  LeafletMap: ({ children }: { children: ReactNode }) => <div data-testid="map">{children}</div>,
  TileLayer: (props: Record<string, unknown>) => {
    tileLayerProps.push(props)
    return null
  },
  useMap: () => ({
    getPane: vi.fn(() => ({ style: {} })),
    createPane: vi.fn(() => ({ style: {} })),
    getCenter: vi.fn(),
    getZoom: vi.fn(() => 12),
    getBounds: vi.fn(),
    getContainer: vi.fn(() => document.body),
    setView: vi.fn(),
    fitBounds: vi.fn(),
  }),
  useMapEvents: () => null,
  Marker: () => null,
  Circle: () => null,
}))
vi.mock('./site-map-viewer-site-map-node-markers', () => ({ NodeMarkers: () => null }))
vi.mock('./site-map-viewer-site-map-gateway-marker', () => ({ GatewayMarker: () => null }))
vi.mock('./site-map-viewer-site-map-user-location-marker', () => ({ UserLocationMarker: () => null }))
vi.mock('./site-map-viewer-site-map-overlay-image', () => ({ OverlayImage: () => null }))
vi.mock('./site-map-viewer-site-map-mesh-overlay', () => ({ MeshOverlay: () => null }))
vi.mock('./site-map-viewer-site-map-asset-tag-markers', () => ({ AssetTagMarkers: () => null }))
vi.mock('./site-map-viewer-site-map-events-handler', () => ({ MapEventsHandler: () => null }))

const { MapContainer } = await import('./site-map-viewer-site-map-container')

describe('MapContainer', () => {
  it('draws no tile layer, on a plain grid, when the product supplies none', () => {
    tileLayerProps.length = 0
    renderWithProviders(<MapContainer nodes={[]} />)
    expect(tileLayerProps).toEqual([])
  })

  it("draws the product's layer and its labels, each naming the console only by origin", () => {
    tileLayerProps.length = 0
    renderWithProviders(
      <MapTileLayersProvider layers={{ street: { light: DARK, dark: DARK } }}>
        <MapContainer nodes={[]} />
      </MapTileLayersProvider>
    )
    const drawn = new Map(tileLayerProps.map(p => [p.url, p]))
    expect([...drawn.keys()]).toEqual([DARK.url, DARK.labelsUrl])
    for (const props of drawn.values()) {
      expect(props.referrerPolicy).toBe(TILE_REFERRER_POLICY)
    }
  })
})
