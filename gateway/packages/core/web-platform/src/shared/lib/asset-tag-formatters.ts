// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Asset Tag Formatters
 *
 * Pure helpers for formatting MAC addresses and RSSI values for the
 * asset-tags UI. Hoisted from per-widget VMs so multiple widgets
 * (overview KPI, list rows, device-detail tab) can share them
 * without crossing widget→widget import boundaries.
 */

/**
 * Format a 12-hex-char MAC string as "XX:XX:XX:XX:XX:XX" uppercase.
 * Strips non-hex characters first, left-pads to 12, uppercases, then
 * inserts colons between octets.
 */
export function formatMac(mac: string): string {
  const clean = mac
    .replace(/[^0-9a-fA-F]/g, '')
    .padStart(12, '0')
    .toUpperCase()
  return [
    clean.slice(0, 2),
    clean.slice(2, 4),
    clean.slice(4, 6),
    clean.slice(6, 8),
    clean.slice(8, 10),
    clean.slice(10, 12),
  ].join(':')
}

/**
 * Format an RSSI value in dBm with a Unicode minus sign (U+2212) to
 * match other RSSI displays in the app. Rounds to the nearest integer.
 */
export function formatRssiDbm(dbm: number): string {
  const rounded = Math.round(dbm).toString()
  return rounded.startsWith('-') ? `−${rounded.slice(1)} dBm` : `${rounded} dBm`
}
