// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The site location, as every screen that shows it states it.
 *
 * A gateway whose location was never set reports no coordinates (and a
 * `locationSet: false` flag) rather than a filled-in place, so each screen
 * says so in the same words instead of drawing a pin or printing numbers.
 */
export const LOCATION_NOT_SET = 'Location not set'

/** "lat, lng" to 4 decimals, or `LOCATION_NOT_SET` when either is missing. */
export function formatSiteCoordinates(
  lat: number | null | undefined,
  lng: number | null | undefined
): string {
  if (lat == null || lng == null) return LOCATION_NOT_SET
  return `${lat.toFixed(4)}, ${lng.toFixed(4)}`
}
