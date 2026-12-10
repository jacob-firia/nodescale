// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, test } from 'vitest'
import { formatSiteCoordinates, LOCATION_NOT_SET } from './site-location'

describe('formatSiteCoordinates', () => {
  test('a set location reads as its coordinates', () => {
    expect(formatSiteCoordinates(40.097919, -40.02407)).toBe(
      '40.0979, -40.0241'
    )
  })

  test('an unset location reads "Location not set", never a filled-in place', () => {
    expect(formatSiteCoordinates(null, null)).toBe(LOCATION_NOT_SET)
    expect(LOCATION_NOT_SET).toBe('Location not set')
  })

  test('half a location is not a location', () => {
    expect(formatSiteCoordinates(40.1, null)).toBe(LOCATION_NOT_SET)
  })

  test('0, 0 is a real place, not an unset location', () => {
    expect(formatSiteCoordinates(0, 0)).toBe('0.0000, 0.0000')
  })
})
