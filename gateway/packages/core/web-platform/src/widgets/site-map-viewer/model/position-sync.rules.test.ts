// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * How a position is spelled on the map, pinned.
 *
 * The wire carries decimicrodegrees, and an unformatted value reads
 * `451234567` — not a position anyone can place. The popup shows the device's
 * position and the gateway's target through this one spelling, so the two rows
 * cannot come to different answers about what a coordinate looks like.
 *
 * There is no undo rule: the popup states both positions, and the way back
 * from a drag is another drag.
 */

import { describe, test, expect } from 'vitest'
import { formatDegrees, formatLatLon } from './position-sync.rules'

describe('one axis', () => {
  test('converts decimicrodegrees to degrees at map precision', () => {
    expect(formatDegrees(400995390)).toBe('40.09954°')
    expect(formatDegrees(-400237337)).toBe('-40.02373°')
  })

  test('reads as an em dash when there is no value', () => {
    // A missing axis is not zero. Zero is a real place off West Africa.
    expect(formatDegrees(undefined)).toBe('—')
    expect(formatDegrees(null)).toBe('—')
  })

  test('keeps a genuine zero', () => {
    expect(formatDegrees(0)).toBe('0.00000°')
  })
})

describe('a whole position', () => {
  test('joins both axes, because half a position is nowhere', () => {
    expect(formatLatLon(400995390, -400237337)).toBe('40.09954°, -40.02373°')
  })

  test('shows which half is missing rather than hiding the row', () => {
    expect(formatLatLon(400995390, undefined)).toBe('40.09954°, —')
  })
})
