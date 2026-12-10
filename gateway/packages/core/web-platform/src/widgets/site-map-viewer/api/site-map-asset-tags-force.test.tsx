// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The asset-tag layer has two independent inputs: the operator's saved
 * preference, and a claim held by any embedded preview that needs the layer
 * regardless of that preference.
 *
 * These tests pin the property that motivated the split — a preview never
 * changes what the operator saved — plus the multi-claim and clamping
 * behaviour a plain boolean would get wrong.
 *
 * Runs in the jsdom project (via the .test.tsx extension) so the real
 * localStorage API is available.
 */

import { beforeEach, describe, expect, it } from 'vitest'

import { selectAssetTagsRendered, useSiteMapStore } from './site-map.store'

const KEY = 'iot-site-map-preferences'

const rendered = () => selectAssetTagsRendered(useSiteMapStore.getState())

function savedPreference(): boolean {
  const raw = localStorage.getItem(KEY)
  expect(raw).not.toBeNull()
  return JSON.parse(raw as string).state.assetTagsVisible as boolean
}

describe('asset-tag layer visibility', () => {
  beforeEach(() => {
    localStorage.clear()
    useSiteMapStore.getState().reset()
  })

  it('renders the layer for a preview while the operator has it off', () => {
    expect(rendered()).toBe(false)

    useSiteMapStore.getState().acquireAssetTagsForce()

    expect(rendered()).toBe(true)
    expect(useSiteMapStore.getState().assetTagsVisible).toBe(false)
  })

  it('never writes a preview claim to localStorage', () => {
    useSiteMapStore.getState().acquireAssetTagsForce()

    expect(savedPreference()).toBe(false)
    expect(localStorage.getItem(KEY)).not.toContain('assetTagsForceCount')
  })

  it('keeps rendering while a second claim outlives the first', () => {
    const s = useSiteMapStore.getState()
    s.acquireAssetTagsForce()
    s.acquireAssetTagsForce()

    useSiteMapStore.getState().releaseAssetTagsForce()

    // The case a boolean gets wrong: one preview unmounting must not switch
    // the layer off underneath another that is still on screen.
    expect(rendered()).toBe(true)

    useSiteMapStore.getState().releaseAssetTagsForce()
    expect(rendered()).toBe(false)
  })

  it('leaves the operator back where they started once claims are released', () => {
    const s = useSiteMapStore.getState()
    s.acquireAssetTagsForce()
    useSiteMapStore.getState().releaseAssetTagsForce()

    expect(rendered()).toBe(false)
    expect(savedPreference()).toBe(false)
  })

  it('clamps an unmatched release at zero', () => {
    const s = useSiteMapStore.getState()
    s.releaseAssetTagsForce()
    useSiteMapStore.getState().releaseAssetTagsForce()

    expect(useSiteMapStore.getState().assetTagsForceCount).toBe(0)

    // A negative count would swallow the next acquire.
    useSiteMapStore.getState().acquireAssetTagsForce()
    expect(rendered()).toBe(true)
  })

  it('lets the operator toggle their preference while a claim is held', () => {
    useSiteMapStore.getState().acquireAssetTagsForce()
    useSiteMapStore.getState().toggleAssetTags()

    expect(useSiteMapStore.getState().assetTagsVisible).toBe(true)
    expect(savedPreference()).toBe(true)

    useSiteMapStore.getState().releaseAssetTagsForce()

    // Their choice survives the preview going away.
    expect(rendered()).toBe(true)
  })
})
