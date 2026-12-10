// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from 'vitest'

import {
  buildNodePositionProperties,
  nodePositionWrite,
  toDecimicrodegrees,
} from './node-position'
import { NODE_SET } from '../../../shared/config'

// degrees → decimicrodegrees (INT32), the mirror of the backend resolver's ÷1e7.
describe('toDecimicrodegrees', () => {
  it('scales decimal degrees by 1e7', () => {
    expect(toDecimicrodegrees(33.75)).toBe(337500000)
  })

  it('rounds a fractional decimicrodegree to the nearest integer', () => {
    // 33.123456789 * 1e7 = 331234567.89 → 331234568
    expect(toDecimicrodegrees(33.123456789)).toBe(331234568)
  })

  it('rounds negative values to the nearest integer', () => {
    // -111.123456789 * 1e7 = -1111234567.89 → -1111234568
    expect(toDecimicrodegrees(-111.123456789)).toBe(-1111234568)
  })

  it('handles zero', () => {
    expect(toDecimicrodegrees(0)).toBe(0)
  })
})

// degrees → node property map. Property key is `lon`, not `lng`.
describe('buildNodePositionProperties', () => {
  it('converts decimal degrees to decimicrodegrees', () => {
    expect(buildNodePositionProperties(33.75, -111.2)).toEqual({
      lat: 337500000,
      lon: -1112000000,
    })
  })

  it('uses the firmware property key `lon` (not `lng`)', () => {
    const result = buildNodePositionProperties(10, 20)
    expect(result).toHaveProperty('lon')
    expect(result).not.toHaveProperty('lng')
  })

  it('handles zero', () => {
    expect(buildNodePositionProperties(0, 0)).toEqual({ lat: 0, lon: 0 })
  })
})

describe('nodePositionWrite', () => {
  it('wraps the position in the feature set the location lives in', () => {
    expect(nodePositionWrite(51.5, -0.12)).toEqual({
      [NODE_SET]: { lat: 515000000, lon: -1200000 },
    })
  })
})
