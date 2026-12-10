// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Pure helpers for laying out single-anchor asset-tag marks on a fixed-pixel
 * ring around their anchor node. Used by site-map-viewer.
 *
 * - `seedAngleForAnchor` derives a stable starting angle in [0, 360) from
 *   the anchor's MAC, so the ring orientation is deterministic per-anchor.
 * - `slotAngle` evenly spaces N tags around the ring starting at the seed.
 * - `ringRadiusFor` widens the ring as N grows so co-located tags don't
 *   overlap.
 *
 * No React, no DOM, no Leaflet — pure number math. The pixel→latLng
 * projection lives in the rendering component because it depends on the
 * live Map ref.
 */

export const RING_BASE_RADIUS_PX = 56
export const RING_GROWTH_PX = 8

const FNV_OFFSET_BASIS_32 = 0x811c9dc5
const FNV_PRIME_32 = 0x01000193

function fnv1a32(input: string): number {
  let hash = FNV_OFFSET_BASIS_32
  for (let i = 0; i < input.length; i++) {
    hash ^= input.charCodeAt(i)
    hash = Math.imul(hash, FNV_PRIME_32)
  }
  return hash >>> 0 // unsigned 32-bit
}

/** Stable angle in [0, 360) derived from the anchor MAC. */
export function seedAngleForAnchor(anchorMac: string): number {
  return fnv1a32(anchorMac.toLowerCase()) % 360
}

/** Position the i-th of N slots evenly around the ring, starting at `seedDeg`. */
export function slotAngle(
  seedDeg: number,
  slotIndex: number,
  slotCount: number
): number {
  if (slotCount <= 0) throw new Error('slotCount must be >= 1')
  return (seedDeg + (slotIndex * 360) / slotCount) % 360
}

/**
 * Ring radius in pixels: base radius for ≤ 2 tags (chip width is enough
 * separation), then widens by RING_GROWTH_PX per additional tag past 2 to
 * keep co-located chips visually distinct.
 */
export function ringRadiusFor(slotCount: number): number {
  return RING_BASE_RADIUS_PX + Math.max(0, slotCount - 2) * RING_GROWTH_PX
}
