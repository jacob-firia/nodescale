import { NODE_SET } from '../../../shared/config'
// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Node position conversion.
 *
 * Pure helpers (no React/DOM) so they run in the fast `unit` test tier. Shared
 * by the site-map reposition flow and the commissioning wizard — both write the
 * device's `node` location, which the firmware stores as decimicrodegrees
 * (degrees × 1e7, INT32). Mirror of the backend resolver's ÷1e7.
 */

/**
 * Convert one decimal-degree axis to decimicrodegrees (degrees × 1e7), the
 * INT32 unit the `node.lat` / `node.lon` properties carry on the wire.
 */
export function toDecimicrodegrees(degrees: number): number {
  return Math.round(degrees * 1e7)
}

/**
 * Convert a decimal-degree lat/lng to the `node` property map the device
 * expects.
 *
 * NOTE: the returned longitude key is `lon` — the firmware/feature-set property
 * name inside the `node` feature set — NOT `lng`.
 */
export function buildNodePositionProperties(
  lat: number,
  lng: number
): { lat: number; lon: number } {
  return { lat: toDecimicrodegrees(lat), lon: toDecimicrodegrees(lng) }
}

/**
 * The `properties` body of `PUT /nodes/{id}/properties` that sets a node's
 * location, so a caller writes a position without naming the feature set.
 */
export function nodePositionWrite(
  lat: number,
  lng: number
): { [NODE_SET]: { lat: number; lon: number } } {
  return { [NODE_SET]: buildNodePositionProperties(lat, lng) }
}
