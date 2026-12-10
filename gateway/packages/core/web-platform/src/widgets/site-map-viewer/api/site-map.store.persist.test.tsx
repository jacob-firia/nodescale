// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Persistence tests for the site-map store.
 *
 * The layers drawer's view toggles are the operator's saved preferences and must
 * survive a reload; everything else in the store describes the current visit
 * and must stay out of localStorage.
 *
 * Runs in the jsdom project (via the .test.tsx extension) so the real
 * localStorage API is available — under node the persist middleware falls back
 * to in-memory storage and the key is never visible on the global.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest'

import { useSiteMapStore } from './site-map.store'

const KEY = 'iot-site-map-preferences'

function persisted(): Record<string, unknown> {
  const raw = localStorage.getItem(KEY)
  expect(raw).not.toBeNull()
  return JSON.parse(raw as string).state as Record<string, unknown>
}

function seed(payload: { state: Record<string, unknown>; version?: number }) {
  localStorage.setItem(KEY, JSON.stringify(payload))
}

describe('site-map store persistence', () => {
  beforeEach(() => {
    localStorage.clear()
    useSiteMapStore.getState().reset()
  })

  it('saves each of the view toggles', () => {
    const s = useSiteMapStore.getState()
    s.toggleDotMode()
    s.toggleMapType()
    s.toggleMeshLayer('2p4ghz', ['subghz', '2p4ghz'])
    s.toggleAssetTags()

    expect(persisted()).toMatchObject({
      dotModeEnabled: true,
      mapType: 'satellite',
      meshOverlayVisible: true,
      hiddenMeshes: ['subghz'],
      assetTagsVisible: true,
    })
  })

  it('saves a toggle turned back off, rather than dropping the key', () => {
    // An absent key falls back to the default, which is also `false` — so this
    // only proves anything because the payload is asserted to contain the key.
    const s = useSiteMapStore.getState()
    s.toggleDotMode()
    useSiteMapStore.getState().toggleDotMode()

    const state = persisted()
    expect(state).toHaveProperty('dotModeEnabled', false)
  })

  it('applies a pre-seeded payload at the current version', () => {
    seed({
      state: {
        dotModeEnabled: true,
        mapType: 'satellite',
        meshOverlayVisible: true,
        assetTagsVisible: true,
      },
      version: 1,
    })

    useSiteMapStore.persist.rehydrate()

    const s = useSiteMapStore.getState()
    expect(s.dotModeEnabled).toBe(true)
    expect(s.mapType).toBe('satellite')
    expect(s.meshOverlayVisible).toBe(true)
    expect(s.assetTagsVisible).toBe(true)
  })

  it('applies an unversioned payload written before versioning existed', () => {
    // Adding `version` to the persist config must not discard preferences an
    // operator already has. The middleware only treats a stored version as
    // mismatched when it is a number, and payloads written before the version
    // was added carry none — so they load unchanged.
    seed({
      state: { dotModeEnabled: true, mapType: 'satellite' },
      // no `version` key at all
    })

    useSiteMapStore.persist.rehydrate()

    const s = useSiteMapStore.getState()
    expect(s.dotModeEnabled).toBe(true)
    expect(s.mapType).toBe('satellite')
  })

  it('falls back to defaults for a payload from an unknown version', () => {
    // No `migrate` is provided, so an unrecognised version is dropped rather
    // than applied. Pinned because the alternative — rehydrating a shape this
    // build does not understand — is the failure the version exists to prevent.
    const errors = vi.spyOn(console, 'error').mockImplementation(() => {})

    seed({
      state: {
        dotModeEnabled: true,
        mapType: 'satellite',
        meshOverlayVisible: true,
        assetTagsVisible: true,
      },
      version: 99,
    })

    useSiteMapStore.persist.rehydrate()

    const s = useSiteMapStore.getState()
    expect(s.dotModeEnabled).toBe(false)
    expect(s.mapType).toBe('street')
    expect(s.meshOverlayVisible).toBe(false)
    expect(s.assetTagsVisible).toBe(false)
    expect(errors).toHaveBeenCalledOnce()

    errors.mockRestore()
  })

  it('keeps per-visit state out of the payload', () => {
    const s = useSiteMapStore.getState()
    s.setGateway({ lat: 33.5, lng: -101.9 })
    s.selectNode('N-1')
    s.setHighlightedNode('N-1')
    s.setFilters({ status: 'alarm' })
    s.startRepositioning('N-1', { lat: 33.5, lng: -101.9 })

    const state = persisted()
    expect(Object.keys(state).sort()).toEqual([
      'assetTagsVisible',
      'dotModeEnabled',
      'hiddenMeshes',
      'mapType',
      'meshOverlayVisible',
    ])

    // Spelled out because each of these would misbehave if restored: a stale
    // viewport, a dead setTimeout handle, reopened panels, a drag that is not
    // happening.
    for (const key of [
      'mapView',
      'viewportBounds',
      'gateway',
      'gatewayReady',
      'selectedNodeId',
      'highlightedNodeId',
      'highlightTimer',
      'repositioning',
      'overlay',
      'userLocation',
      'devicePanelOpen',
      'filters',
    ]) {
      expect(state).not.toHaveProperty(key)
    }
  })
})
