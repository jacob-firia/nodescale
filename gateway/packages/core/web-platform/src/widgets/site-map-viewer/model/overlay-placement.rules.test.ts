// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, test } from 'vitest'
import { initialOverlayBounds } from './overlay-placement.rules'

describe('initialOverlayBounds', () => {
  test('inside the viewport the map has reported', () => {
    const [[south, west], [north, east]] = initialOverlayBounds(
      { north: 10, south: 0, east: 10, west: 0 },
      { lat: 50, lng: 50 }
    )
    expect(south).toBeCloseTo(6.5)
    expect(north).toBeCloseTo(9)
    expect(west).toBeCloseTo(3)
    expect(east).toBeCloseTo(7)
  })

  test('before the viewport is known, centred on the map, not a fixed place', () => {
    const center = { lat: 51.5, lng: -0.12 }
    const [[south, west], [north, east]] = initialOverlayBounds(null, center)

    expect((south + north) / 2).toBeCloseTo(center.lat, 10)
    expect((west + east) / 2).toBeCloseTo(center.lng, 10)
    expect(north - south).toBeGreaterThan(0)
    expect(north - south).toBeLessThan(0.01)
  })

  test('the fallback follows the map wherever it is', () => {
    const a = initialOverlayBounds(null, { lat: 51.5, lng: -0.12 })
    const b = initialOverlayBounds(null, { lat: -33.9, lng: 151.2 })
    expect(a).not.toEqual(b)
  })
})
