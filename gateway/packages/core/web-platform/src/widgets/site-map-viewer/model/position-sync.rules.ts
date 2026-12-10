// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A marker's position, spelled the way an operator reads it.
 *
 * `node.lat` and `node.lon` are two properties on the wire but one fact
 * about where a unit stands, so the map presents them together and this
 * module owns the spelling.
 *
 * The popup shows what the device reports and what the gateway is asking
 * for; there is no undo write, and the way back from a drag is another drag.
 */

/**
 * Decimicrodegrees back to the degrees an operator reads off a map.
 *
 * The wire unit is degrees × 1e7 (INT32), so an unformatted value reads
 * `451234567`, which is not a position anyone can place.
 */
export function formatDegrees(value: unknown): string {
  return typeof value === 'number' ? `${(value / 1e7).toFixed(5)}°` : '—'
}

/**
 * A whole position — the unit the map's popup shows, because a lone latitude
 * is not somewhere a unit can be.
 */
export function formatLatLon(lat: unknown, lon: unknown): string {
  return `${formatDegrees(lat)}, ${formatDegrees(lon)}`
}
