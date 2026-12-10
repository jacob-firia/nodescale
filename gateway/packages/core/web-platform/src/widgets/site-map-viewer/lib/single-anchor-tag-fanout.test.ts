// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'

import {
  RING_BASE_RADIUS_PX,
  RING_GROWTH_PX,
  ringRadiusFor,
  seedAngleForAnchor,
  slotAngle,
} from './single-anchor-tag-fanout'

describe('seedAngleForAnchor', () => {
  it('returns a stable angle in [0, 360) for a given anchor MAC', () => {
    const a = seedAngleForAnchor('AA:BB:CC:DD:EE:FF')
    const b = seedAngleForAnchor('AA:BB:CC:DD:EE:FF')
    expect(a).toBe(b)
    expect(a).toBeGreaterThanOrEqual(0)
    expect(a).toBeLessThan(360)
  })

  it('is case-insensitive on the anchor MAC', () => {
    expect(seedAngleForAnchor('AA:BB:CC:DD:EE:FF')).toBe(
      seedAngleForAnchor('aa:bb:cc:dd:ee:ff')
    )
  })

  it('produces different seeds for different anchors', () => {
    const seeds = new Set([
      seedAngleForAnchor('00:11:22:33:44:55'),
      seedAngleForAnchor('AA:BB:CC:DD:EE:FF'),
      seedAngleForAnchor('11:22:33:44:55:66'),
    ])
    expect(seeds.size).toBeGreaterThan(1) // not all collisions
  })
})

describe('slotAngle', () => {
  it('places slot 0 at the seed angle', () => {
    expect(slotAngle(45, 0, 3)).toBe(45)
  })

  it('evenly spaces slots around the ring', () => {
    expect(slotAngle(0, 0, 4)).toBe(0)
    expect(slotAngle(0, 1, 4)).toBe(90)
    expect(slotAngle(0, 2, 4)).toBe(180)
    expect(slotAngle(0, 3, 4)).toBe(270)
  })

  it('wraps angles past 360', () => {
    expect(slotAngle(350, 1, 4)).toBe(80) // (350 + 90) % 360
  })

  it('throws for slotCount <= 0', () => {
    expect(() => slotAngle(0, 0, 0)).toThrow()
    expect(() => slotAngle(0, 0, -1)).toThrow()
  })
})

describe('ringRadiusFor', () => {
  it('uses the base radius for 1 tag', () => {
    expect(ringRadiusFor(1)).toBe(RING_BASE_RADIUS_PX)
  })

  it('keeps the base radius for 2 tags (180 degrees apart, no widening needed)', () => {
    expect(ringRadiusFor(2)).toBe(RING_BASE_RADIUS_PX)
  })

  it('grows by 8 px per additional tag past 2', () => {
    expect(ringRadiusFor(3)).toBe(RING_BASE_RADIUS_PX + 1 * RING_GROWTH_PX)
    expect(ringRadiusFor(4)).toBe(RING_BASE_RADIUS_PX + 2 * RING_GROWTH_PX)
    expect(ringRadiusFor(5)).toBe(RING_BASE_RADIUS_PX + 3 * RING_GROWTH_PX)
    expect(ringRadiusFor(6)).toBe(RING_BASE_RADIUS_PX + 4 * RING_GROWTH_PX)
    expect(ringRadiusFor(8)).toBe(RING_BASE_RADIUS_PX + 6 * RING_GROWTH_PX)
  })

  it('returns the base radius for slotCount <= 0 (defensive, never expected at runtime)', () => {
    expect(ringRadiusFor(0)).toBe(RING_BASE_RADIUS_PX)
    expect(ringRadiusFor(-1)).toBe(RING_BASE_RADIUS_PX)
  })
})
