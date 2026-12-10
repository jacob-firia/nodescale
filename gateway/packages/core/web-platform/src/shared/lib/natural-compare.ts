// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Natural ("human") ordering for device names and other alphanumeric labels.
 *
 * A plain string comparison comes out as N-1, N-10, N-2 because it compares
 * "1" against "2" one character at a time. Operators read a row list expecting
 * N-1, N-2, N-10 — the digit runs are quantities, not characters. Names here
 * follow the Block-Row convention (N-7, WP-A3R05), so every list of them is
 * exposed to this.
 *
 * A single shared Intl.Collator instance is the cheap way to get it: options are
 * parsed once instead of on every comparison, which matters for a table sorting
 * a few hundred rows on each header click.
 *
 * - `numeric: true` compares embedded digit runs as numbers.
 * - `sensitivity: 'base'` makes it case- and accent-insensitive, matching the
 *   case-insensitive ordering these tables already used.
 */
const collator = new Intl.Collator(undefined, {
  numeric: true,
  sensitivity: 'base',
})

/**
 * Compare two strings in natural order.
 *
 * Returns a negative number when `a` sorts first, positive when `b` does, and 0
 * when they tie — the contract `Array.prototype.sort` expects.
 */
export function naturalCompare(a: string, b: string): number {
  return collator.compare(a, b)
}
