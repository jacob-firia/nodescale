// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Firmware Version Order
 *
 * Pure TypeScript: zero React, zero Zod, zero npm imports.
 *
 * An image version is "1.2"; a bundle version is "<app>@<version>"
 * ("envsensor@0.3.0"), whose version half is free-form ("1.0.0-rc1").
 */

import { parseBundleId } from './firmware-processor'

const NUMERIC_SEGMENT = /^\d+$/

/** Compare one version segment: numerically when both are numbers, else as text. */
function compareSegments(a: string | undefined, b: string | undefined): number {
  const sa = a ?? '0'
  const sb = b ?? '0'
  if (NUMERIC_SEGMENT.test(sa) && NUMERIC_SEGMENT.test(sb)) {
    return Number(sa) - Number(sb)
  }
  return sa.localeCompare(sb)
}

function compareVersionStrings(a: string, b: string): number {
  const pa = a.split(/[.+-]/)
  const pb = b.split(/[.+-]/)
  const len = Math.max(pa.length, pb.length)
  for (let i = 0; i < len; i++) {
    const cmp = compareSegments(pa[i], pb[i])
    if (cmp !== 0) return cmp
  }
  return 0
}

/**
 * Compare two version strings numerically (e.g. "1.0" vs "2.1").
 * Returns negative if a < b, positive if a > b, zero if equal.
 *
 * Application bundle versions ("envsensor@0.3.0") compare by application
 * name first and then by version; a bundle version's free-form segments
 * ("1.0.0-rc1") compare as text where they are not numbers.
 */
export function compareVersions(a: string, b: string): number {
  const ba = parseBundleId(a)
  const bb = parseBundleId(b)
  if (ba && bb) {
    if (ba.app !== bb.app) return ba.app.localeCompare(bb.app)
    return compareVersionStrings(ba.version, bb.version)
  }
  return compareVersionStrings(a, b)
}

/**
 * Whether a node reporting `current` already runs `target`. Images report a
 * number (0.9 for "0.9"), which the gateway float32-canonicalizes, so they
 * compare as versions rather than as text; a bundle compares as its string.
 */
export function runsVersion(
  current: string | number | null | undefined,
  target: string
): boolean {
  if (current === null || current === undefined || current === '') return false
  return compareVersions(String(current), target) === 0
}
