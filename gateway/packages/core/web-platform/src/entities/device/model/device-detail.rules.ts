// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Device Detail Hub Rules
 *
 * Pure utility functions for the device-detail hub UI components.
 * Local copies to avoid direct parent-domain imports — parent barrel
 * (@/routes/assets) does not expose these functions.
 */

import type { LampStatus } from './device-detail.types'

/** Valid lamp status string values, for O(1) membership check. */
const VALID_LAMP_STATUSES = new Set<string>(['R', 'Y', 'G', 'Off'])

/**
 * Safely narrow a string | null to the typed LampStatus union.
 * Returns null for null or unrecognised strings.
 */
export function toLampStatus(value: string | null): LampStatus {
  if (value === null || !VALID_LAMP_STATUSES.has(value)) return null
  return value as LampStatus
}

/**
 * Compute mesh success rate as a formatted percentage string.
 * Returns null when required counters are unavailable or poll count is zero.
 * Example: 95 poll, 90 response → "95".
 *
 * A pure function apart from DeviceDetailHealthSection, so the 100% coverage
 * rule can reach it.
 */
export function toMeshSuccessRate(
  responseCount: number | null | undefined,
  pollCount: number | null | undefined
): string | null {
  if (responseCount == null || pollCount == null || pollCount === 0) return null
  return ((responseCount / pollCount) * 100).toFixed(0)
}
