// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Pure helpers for the sync-status hook: property keys and page labels.
 *
 * Choosing which value a surface shows is `sync-status.derive.ts`'s job,
 * decided from the gateway's judgment rather than from a poll count the
 * frontend keeps for itself.
 */

const PAGE_LABELS: Record<string, string> = {
  control: 'Control',
  installation: 'Installation',
  commissioning: 'Commissioning',
  properties: 'Properties',
  hardware: 'Hardware',
  overview: 'Overview',
  alarms: 'Alarms',
}

/**
 * Derive the human-readable page segment from a URL pathname.
 * Scans path segments from right to left and returns the first match
 * from the PAGE_LABELS lookup.
 */
export function derivePageSegment(pathname: string): string {
  const segments = pathname.split('/').filter(Boolean)
  for (let i = segments.length - 1; i >= 0; i--) {
    const label = PAGE_LABELS[segments[i]!]
    if (label) return label
  }
  return 'Dashboard'
}

/** Build a compound key from feature set and property name. */
export function propertyKey(featureSet: string, property: string): string {
  return `${featureSet}.${property}`
}
