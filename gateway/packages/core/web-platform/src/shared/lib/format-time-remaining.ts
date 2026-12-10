// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Format seconds into compact time remaining (e.g. "24m", "1h 15m", "<1m").
 * Returns empty string for null/undefined/zero/negative values.
 */
export function formatTimeRemaining(
  seconds: number | null | undefined
): string {
  if (seconds == null || seconds <= 0) return ''
  if (seconds < 60) return '<1m'
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m`
  const h = Math.floor(seconds / 3600)
  const m = Math.round((seconds % 3600) / 60)
  return m > 0 ? `${h}h ${m}m` : `${h}h`
}
