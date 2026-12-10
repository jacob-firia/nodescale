// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Middle truncation that preserves the tail of the string.
 *
 * Device names follow the Block-Row convention (e.g. WP-A3R05) where
 * adjacent rows differ only in the final characters — end-ellipsis would
 * render neighbouring rows identically and falsely confirm identity, so
 * the discriminating suffix must survive truncation.
 */
export function truncateMiddle(value: string, max: number, tail = 7): string {
  if (value.length <= max) return value
  if (max < 2) return value.slice(0, max)
  if (max <= tail + 1) return `…${value.slice(-(max - 1))}`
  return `${value.slice(0, max - tail - 1)}…${value.slice(-tail)}`
}
