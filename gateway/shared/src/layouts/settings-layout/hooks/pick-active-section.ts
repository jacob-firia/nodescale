// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Pure function: given an ordered list of section IDs, a set of currently
 * intersecting IDs, and whether the container is scrolled to the bottom,
 * return the ID that should be highlighted in the nav.
 *
 * Rules:
 * 1. If at bottom → last id (the last section is always reachable)
 * 2. Otherwise → last intersecting id in document order
 * 3. Fallback → first id
 */
export function pickActiveSection(
  ids: readonly string[],
  intersecting: ReadonlySet<string>,
  atBottom: boolean
): string {
  if (ids.length === 0) return ''
  if (atBottom) return ids[ids.length - 1]!

  // Walk in document order, pick the last one that's intersecting
  let active = ids[0]!
  for (const id of ids) {
    if (intersecting.has(id)) active = id
  }
  return active
}
