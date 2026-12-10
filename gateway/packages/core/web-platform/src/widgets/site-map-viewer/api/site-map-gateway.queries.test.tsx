// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Where the site map opens when the site location may never have been set.
 *
 * A located site opens on its gateway. An unlocated site has no gateway to
 * open on, and must not be given one: a filled-in point would put a gateway
 * marker at another site. It opens on its devices when they have positions,
 * and on the whole world when nothing does. A console may ask a located site
 * to open framed to its gateway and devices instead.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { cleanup, renderHook } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import type { ReactNode } from 'react'

import { useSiteMapStore } from './site-map.store'
import { MAP_DEFAULTS } from '../model/site-map.constants'
import type { NodeSummaryDomainEntry } from '../../../entities/node/model/node-summary.types'

type Settings = {
  gatewayLat: number | null
  gatewayLng: number | null
  locationSet: boolean
}
let query: { data: Settings | undefined; isError: boolean }

vi.mock('../../../entities/settings/api/settings.queries', () => ({
  useGatewaySettings: () => query,
}))

const { useSiteMapGatewaySync } = await import('./site-map-gateway.queries')

const UNSET: Settings = {
  gatewayLat: null,
  gatewayLng: null,
  locationSet: false,
}
const SYNTHETIC_SITE = { lat: 40.097, lng: -40.023 }

function placed(lat: number | null, lng: number | null) {
  return { id: `wp-${lat}-${lng}`, lat, lng } as NodeSummaryDomainEntry
}

function sync(
  nodes: ReadonlyArray<NodeSummaryDomainEntry> = [],
  openOn: 'gateway' | 'fleet' = 'gateway',
  route = '/'
) {
  return renderHook(({ wps }) => useSiteMapGatewaySync(wps, openOn), {
    wrapper: ({ children }: { children: ReactNode }) => (
      <MemoryRouter initialEntries={[route]}>{children}</MemoryRouter>
    ),
    initialProps: { wps: nodes },
  })
}

const LOCATED: Settings = {
  gatewayLat: 40.1,
  gatewayLng: -40.02,
  locationSet: true,
}

beforeEach(() => {
  useSiteMapStore.getState().reset()
  query = { data: UNSET, isError: false }
})

afterEach(cleanup)

describe('useSiteMapGatewaySync', () => {
  it('opens a located site on its gateway', () => {
    query = {
      data: { gatewayLat: 40.1, gatewayLng: -40.02, locationSet: true },
      isError: false,
    }
    sync()

    const s = useSiteMapStore.getState()
    expect(s.gateway).toEqual({ lat: 40.1, lng: -40.02 })
    expect(s.gatewayReady).toBe(true)
  })

  it('waits for the settings before opening the map', () => {
    query = { data: undefined, isError: false }
    sync()

    expect(useSiteMapStore.getState().gatewayReady).toBe(false)
  })

  describe('at a located site opening on its fleet', () => {
    it('frames the gateway and every device with a position', () => {
      query = { data: LOCATED, isError: false }
      sync([placed(40.101, -40.021), placed(40.103, -40.018)], 'fleet')

      const { bounds, animate } = useSiteMapStore.getState().mapView
      expect(bounds).not.toBeNull()
      const [[south, west], [north, east]] = bounds!
      expect(south).toBeLessThanOrEqual(40.1) // the gateway, south of them
      expect(north).toBeGreaterThanOrEqual(40.103)
      expect(west).toBeLessThanOrEqual(-40.021)
      expect(east).toBeGreaterThanOrEqual(-40.018)
      expect(animate).toBe(false)
    })

    it('frames devices whose positions arrive after the gateway', () => {
      query = { data: LOCATED, isError: false }
      const hook = sync([], 'fleet')
      expect(useSiteMapStore.getState().mapView.bounds).toBeNull()

      hook.rerender({ wps: [placed(40.101, -40.021)] })

      expect(useSiteMapStore.getState().mapView.bounds).not.toBeNull()
    })

    it('frames them once, leaving later views to the operator', () => {
      query = { data: LOCATED, isError: false }
      const hook = sync([placed(40.101, -40.021)], 'fleet')
      useSiteMapStore.getState().setMapView({ lat: 1, lng: 2 }, 18, false)

      hook.rerender({ wps: [placed(40.101, -40.021), placed(40.2, -39.9)] })

      expect(useSiteMapStore.getState().mapView.bounds).toBeNull()
    })

    it('opens on one device when the link names it', () => {
      query = { data: LOCATED, isError: false }
      sync([placed(40.101, -40.021)], 'fleet', '/?node=wp-40.101--40.021')

      const { bounds, center } = useSiteMapStore.getState().mapView
      expect(bounds).toBeNull()
      expect(center).toEqual({ lat: 40.101, lng: -40.021 })
    })
  })

  it('opens a located site on its gateway, not its fleet, by default', () => {
    query = { data: LOCATED, isError: false }
    sync([placed(40.101, -40.021)])

    const { bounds, center } = useSiteMapStore.getState().mapView
    expect(bounds).toBeNull()
    expect(center).toEqual({ lat: 40.1, lng: -40.02 })
  })

  describe('at an unlocated site', () => {
    it('places no gateway', () => {
      sync()

      const s = useSiteMapStore.getState()
      expect(s.gatewayReady).toBe(true)
      expect(s.gateway).toBeNull()
      expect(s.mapView.center).not.toEqual(SYNTHETIC_SITE)
    })

    it('opens on the whole world when nothing has a position', () => {
      sync([placed(null, null)])

      expect(useSiteMapStore.getState().mapView.zoom).toBe(
        MAP_DEFAULTS.MIN_ZOOM
      )
    })

    it('opens on the devices that have positions', () => {
      sync([placed(51.5, -0.12), placed(51.6, -0.1)])

      const { center, zoom } = useSiteMapStore.getState().mapView
      expect(center.lat).toBeCloseTo(51.55, 5)
      expect(center.lng).toBeCloseTo(-0.11, 5)
      expect(zoom).toBe(MAP_DEFAULTS.GATEWAY_ZOOM)
    })

    it('frames devices whose positions arrive after the map opened', () => {
      const hook = sync([])
      expect(useSiteMapStore.getState().mapView.bounds).toBeNull()

      hook.rerender({ wps: [placed(51.5, -0.12), placed(51.6, -0.1)] })

      expect(useSiteMapStore.getState().mapView.bounds).not.toBeNull()
    })

    it('still opens the map when the settings could not be read', () => {
      query = { data: undefined, isError: true }
      sync()

      const s = useSiteMapStore.getState()
      expect(s.gatewayReady).toBe(true)
      expect(s.gateway).toBeNull()
    })
  })
})
