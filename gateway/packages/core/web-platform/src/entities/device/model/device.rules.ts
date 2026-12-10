// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Device Formatters — Shared Lib
 *
 * Pure formatting utilities for generic device metrics (battery, signal).
 * Promoted from assets/domain/ because BatteryIndicator and SignalBars
 * are used by several top-level sibling routes.
 *
 * Zero external dependencies — TypeScript only, plus the shared mesh grade.
 */

import {
  gradeShare,
  MESH_FAIR_ABOVE_SHARE,
  MESH_HEALTHY_ABOVE_SHARE,
  MESH_VERDICT_LABEL,
  type ShareGrade,
} from '@iot/mesh-condition'
import { computeFleetShareColor } from '../../../shared/lib/freshness/freshness.rules'

// ============================================================================
// Battery
// ============================================================================

/**
 * Get Mantine color for battery SoC percentage.
 * Uses firmware-reported SoC (0-100%) as the canonical battery metric.
 */
export function getBatteryColor(
  soc: number | null | undefined
): 'green' | 'yellow' | 'red' | 'gray' {
  if (soc === null || soc === undefined) return 'gray'
  if (soc >= 40) return 'green'
  if (soc >= 20) return 'yellow'
  return 'red'
}

/**
 * Minimum voltage threshold below which firmware SoC is unreliable.
 * A healthy pack reads volts, far above this; anything below 0.5V means
 * the battery is disconnected or absent.
 */
const BATTERY_VOLTAGE_ABSENT_THRESHOLD = 0.5

/**
 * Return an effective battery SoC that accounts for absent batteries.
 * When voltage is below 0.5V, the firmware SoC is unreliable — return 0.
 */
export function getEffectiveBatterySoc(
  soc: number | null | undefined,
  voltage: number | null | undefined
): number | null {
  if (soc === null || soc === undefined) return null
  if (
    voltage !== null &&
    voltage !== undefined &&
    voltage < BATTERY_VOLTAGE_ABSENT_THRESHOLD
  ) {
    return 0
  }
  return soc
}

// ============================================================================
// RSSI → Percentage Conversion
// ============================================================================

/**
 * `node.meshRssi`'s firmware init value — "this node has never reported a
 * signal", not "the signal is extraordinarily weak".
 */
export const NO_READING_RSSI = -255

/** Signal quality band. `none` means no reading, which is not a weak one. */
export type SignalBand = 'good' | 'fair' | 'weak' | 'none'

/**
 * Band boundaries, as percentages of the {@link rssiToPercent} curve.
 *
 * Exported so legends can print the numbers rather than showing three
 * unexplained colours.
 */
export const SIGNAL_BAND_PCT = { good: 60, fair: 35 } as const

/**
 * Classify signal strength into one band system, used everywhere.
 *
 * The bands are cut on the percent curve, the same one every surface
 * displays; the thresholds are 60/35. Banding raw dBm on one side and percent
 * on the other would disagree by ~13 dB at the boundary that matters.
 */
export function signalBand(rssi: number | null | undefined): SignalBand {
  const pct = rssiToPercent(rssi)
  if (pct === null) return 'none'
  if (pct >= SIGNAL_BAND_PCT.good) return 'good'
  if (pct >= SIGNAL_BAND_PCT.fair) return 'fair'
  return 'weak'
}

/**
 * Convert WiSUN FAN 915 MHz RSSI (dBm) to a signal strength percentage.
 *
 * Uses a logarithmic curve: log10(1 + 9x) maps [0,1] → [0,1] with
 * compression at the top end and more resolution at the bottom, matching
 * how RF link quality actually degrades with distance.
 *
 * Scale: >= -10 dBm → 100%, <= -95 dBm → 10%.
 */
export function rssiToPercent(rssi: number | null | undefined): number | null {
  if (rssi === null || rssi === undefined) return null
  // node.meshRssi's firmware init value. It means "never reported a signal",
  // and clamping it would report 10% — indistinguishable from a real node
  // clinging to the edge of the mesh.
  if (rssi <= NO_READING_RSSI) return null

  const RSSI_MAX = -10
  const RSSI_MIN = -95
  const PCT_MAX = 100
  const PCT_MIN = 10

  const clamped = Math.max(RSSI_MIN, Math.min(RSSI_MAX, rssi))
  const linear = (clamped - RSSI_MIN) / (RSSI_MAX - RSSI_MIN)
  const logScale = Math.log10(1 + 9 * linear)

  return Math.round(PCT_MIN + logScale * (PCT_MAX - PCT_MIN))
}

/**
 * Format RSSI with derived percentage, e.g. "-70 dBm (82%)".
 *
 * A node that has never reported a signal formats as an em dash, not as a
 * reading. The gateway normalizes the -255 sentinel away before it reaches
 * here, but this is the last place a stray one could still be printed at a
 * user, and "-255 dBm" reads like an impossibly weak link rather than an
 * absent one.
 */
export function formatRssiWithPercent(rssi: number | null | undefined): string {
  const pct = rssiToPercent(rssi)
  if (pct === null || rssi === null || rssi === undefined) return '\u2014'
  return `${Math.round(rssi)} dBm (${pct}%)`
}

// ============================================================================
// Mesh Quality (poll success, 0-100 %)
// ============================================================================

/** Mantine colour for each grade of computeFleetShareColor. */
const SHARE_COLOR_CLASS = {
  green: 'green.6',
  yellow: 'yellow.6',
  red: 'red.6',
} as const

/** The mesh badge's word for each grade, so a device and its site speak alike. */
const SHARE_QUALITY = {
  healthy: MESH_VERDICT_LABEL.ok,
  fair: MESH_VERDICT_LABEL.fair,
  degraded: MESH_VERDICT_LABEL.degraded,
} as const satisfies Record<ShareGrade, string>

/**
 * Convert poll success (0-100) to signal bars (0-5).
 *
 * Five bars only in the green grade, three or four in the fair grade, one or
 * two in the degraded grade, so the bar count never contradicts the colour.
 */
export function getPercentBars(pct: number | null | undefined): number {
  if (pct === null || pct === undefined) return 0
  const share = pct / 100
  const grade = gradeShare(share)
  if (grade === 'healthy') return 5
  // The fourth bar and the second each split their grade at its midpoint.
  if (grade === 'fair') {
    return share > (MESH_HEALTHY_ABOVE_SHARE + MESH_FAIR_ABOVE_SHARE) / 2
      ? 4
      : 3
  }
  return share > MESH_FAIR_ABOVE_SHARE / 2 ? 2 : 1
}

/** Mantine colour for poll success, on the mesh cut-offs (above 90 / 60). */
export function getPercentColorClass(pct: number | null | undefined): string {
  if (pct === null || pct === undefined) return 'gray.4'
  return SHARE_COLOR_CLASS[computeFleetShareColor(pct / 100)]
}

/** Grade word for poll success, on the mesh cut-offs (above 90 / 60). */
export function getPercentQuality(pct: number | null | undefined): string {
  if (pct === null || pct === undefined) return MESH_VERDICT_LABEL.unknown
  return SHARE_QUALITY[gradeShare(pct / 100)]
}
