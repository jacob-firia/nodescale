// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Severity color utility — canonical threshold configs for numeric→color mapping.
 *
 * Provides a single function + predefined tier configs so all threshold-based
 * color logic uses the same breakpoints and colors.
 *
 * Domain-layer files (model/, domain/) that cannot import this utility
 * should use these same threshold values inline:
 *   Battery SoC:       40 (green→yellow), 20 (yellow→red)
 *   Percent quality:   90 (green→yellow), 75 (yellow→red)
 *   System health:     50 (green→yellow), 75 (yellow→red)  [inverted: lower is better]
 *   Ratio proximity:   0.5 (green→yellow), 0.8 (yellow→red)
 */

export type SeverityTier = {
  readonly min: number
  readonly color: string
}

/**
 * Get color for a numeric value based on descending threshold tiers.
 * Walks tiers top-to-bottom, returns the first where value >= tier.min.
 */
export function getSeverityColor(
  value: number | null | undefined,
  tiers: readonly SeverityTier[],
  nullColor = 'gray'
): string {
  if (value === null || value === undefined) return nullColor
  for (const tier of tiers) {
    if (value >= tier.min) return tier.color
  }
  // Below all tiers — return the last tier's color as fallback
  return tiers[tiers.length - 1]?.color ?? nullColor
}

// ---------------------------------------------------------------------------
// Predefined tier configs
// ---------------------------------------------------------------------------

/** Battery SoC: >=40 green, >=20 yellow, <20 red */
export const BATTERY_TIERS: readonly SeverityTier[] = [
  { min: 40, color: 'green' },
  { min: 20, color: 'yellow' },
  { min: 0, color: 'red' },
]

/**
 * System health (CPU/mem/disk — inverted: lower is better).
 * Use as: getSeverityColor(100 - value, SYSTEM_HEALTH_TIERS)
 * or use the dedicated tiers below where >=75 is red.
 */
export const SYSTEM_HEALTH_TIERS: readonly SeverityTier[] = [
  { min: 75, color: 'red' },
  { min: 50, color: 'yellow' },
  { min: 0, color: 'green' },
]

/** Ratio proximity (0-1 scale, e.g. value/threshold): >=0.8 red, >=0.5 yellow, <0.5 green */
export const PROXIMITY_TIERS: readonly SeverityTier[] = [
  { min: 0.8, color: 'red' },
  { min: 0.5, color: 'yellow' },
  { min: 0, color: 'green' },
]
