// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { test, expect, vi } from 'vitest'
import { render } from 'vitest-browser-react'
import { TestProviders } from '@iot/web-platform/shared/test-utils/browser'

let mockGatewayReady = false

// Every path below is spelled out against the current filenames. They had all
// drifted after the widget-prefix rename — `../data/site-map.store`,
// `./site-map-gateway-marker` and friends resolved to nothing, so the real
// marker components loaded, imported `Marker` from a Leaflet-bindings mock
// that did not export it, and the suite failed at import before running a
// test.
vi.mock('../api/site-map.store', () => ({
  useSiteMapStore: (selector: (s: Record<string, unknown>) => unknown) =>
    selector({
      gatewayReady: mockGatewayReady,
      mapView: {
        center: { lat: 33.4484, lng: -112.074 },
        zoom: 12,
        bounds: null,
        animate: false,
      },
      mapType: 'street',
      overlay: null,
      dotModeEnabled: false,
      gateway: null,
      originalOverlayBounds: null,
      updateViewportBounds: vi.fn(),
      setMapView: vi.fn(),
      // The same rule the comment below states for exports applies to the keys
      // of this object: a selector reading one that is absent gets `undefined`
      // rather than an error. UserLocationMarker mounts inside this tree and
      // hands its `setUserLocation` to `watchPosition`, so leaving it out threw
      // asynchronously in the geolocation callback -- after the assertions had
      // already passed, which is why vitest reported five green files and a
      // non-zero exit at the same time.
      userLocation: null,
      setUserLocation: vi.fn(),
    }),
}))

vi.mock('./site-map-viewer-site-map-use-map-theme', () => ({
  useMapTheme: () => ({
    url: 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',
    attribution: '',
  }),
  useIsDarkTheme: () => false,
}))

// The map is stubbed so this test measures the container's own skeleton rather
// than a real Leaflet instance. Every component the widget tree imports has to
// appear below: a factory REPLACES the module, so an export it omits is missing
// for the whole graph, and the import fails at load with the module named
// rather than the component that wanted it.
vi.mock('./site-map-viewer-leaflet', () => ({
  Circle: () => null,
  CircleMarker: () => null,
  ImageOverlay: () => null,
  Rectangle: () => null,
  LeafletMap: ({ children }: { children: React.ReactNode }) => (
    <div>{children}</div>
  ),
  TileLayer: () => null,
  useMap: () => ({
    getCenter: vi.fn(),
    getZoom: vi.fn(() => 12),
    getBounds: vi.fn(() => ({
      getNorth: vi.fn(),
      getSouth: vi.fn(),
      getEast: vi.fn(),
      getWest: vi.fn(),
    })),
    getContainer: vi.fn(() => document.body),
    getPane: vi.fn(() => ({ style: {} })),
    createPane: vi.fn(() => ({ style: {} })),
    setView: vi.fn(),
    fitBounds: vi.fn(),
  }),
  useMapEvents: () => null,
  Marker: () => null,
  Polyline: () => null,
  Tooltip: () => null,
  Popup: () => null,
}))

vi.mock('./site-map-viewer-site-map-node-markers', () => ({
  NodeMarkers: () => null,
}))
vi.mock('./site-map-viewer-site-map-gateway-marker', () => ({
  GatewayMarker: () => null,
}))
vi.mock('./site-map-viewer-site-map-overlay-image', () => ({
  OverlayImage: () => null,
}))
vi.mock('./site-map-viewer-site-map-mesh-overlay', () => ({
  MeshOverlay: (_props: { nodes: { id: string }[] }) => null,
}))
vi.mock('./site-map-viewer-site-map-asset-tag-markers', () => ({
  AssetTagMarkers: () => null,
}))

const { MapContainer } = await import('./site-map-viewer-site-map-container')

test('skeleton and loaded states have similar height', async () => {
  mockGatewayReady = false
  const screen = await render(
    <div style={{ width: 800, height: 400 }}>
      <MapContainer nodes={[]} />
    </div>,
    { wrapper: TestProviders }
  )
  const loadingHeight =
    screen.container.firstElementChild!.getBoundingClientRect().height

  mockGatewayReady = true
  await screen.rerender(
    <div style={{ width: 800, height: 400 }}>
      <MapContainer nodes={[]} />
    </div>
  )
  const loadedHeight =
    screen.container.firstElementChild!.getBoundingClientRect().height

  const delta = Math.abs(loadedHeight - loadingHeight)
  expect(delta).toBeLessThanOrEqual(loadingHeight * 0.2)
})
