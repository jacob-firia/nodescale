// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Duration Formatting Utilities
 *
 * Convert alarm duration (in seconds) to human-readable strings.
 */

const SECONDS_PER_MINUTE = 60
const SECONDS_PER_HOUR = 3600
const SECONDS_PER_DAY = 86400

/**
 * Format a duration in seconds to a human-readable string.
 *
 * @param seconds - Duration in seconds, or null
 * @returns Formatted string like "2h 15m", "45m", "< 1m", or "1d 2h", or null if input is null
 *
 * @example
 * formatDuration(null)    // null
 * formatDuration(30)      // "< 1m"
 * formatDuration(120)     // "2m"
 * formatDuration(8100)    // "2h 15m"
 * formatDuration(90000)   // "1d 1h"
 */
export function formatDuration(seconds: number | null): string | null {
  if (seconds === null || !Number.isFinite(seconds) || seconds < 0) {
    return null
  }

  // Less than 1 minute
  if (seconds < SECONDS_PER_MINUTE) {
    return '< 1m'
  }

  // Less than 1 hour - show minutes only
  if (seconds < SECONDS_PER_HOUR) {
    const minutes = Math.floor(seconds / SECONDS_PER_MINUTE)
    return `${minutes}m`
  }

  // Less than 1 day - show hours and minutes
  if (seconds < SECONDS_PER_DAY) {
    const hours = Math.floor(seconds / SECONDS_PER_HOUR)
    const minutes = Math.floor(
      (seconds % SECONDS_PER_HOUR) / SECONDS_PER_MINUTE
    )
    return `${hours}h ${minutes}m`
  }

  // 1+ days - show days and hours
  const days = Math.floor(seconds / SECONDS_PER_DAY)
  const hours = Math.floor((seconds % SECONDS_PER_DAY) / SECONDS_PER_HOUR)
  return `${days}d ${hours}h`
}

/**
 * Format a duration in seconds to a long human-readable string for tooltips.
 *
 * @param seconds - Duration in seconds, or null
 * @returns Formatted string like "1 day, 2 hours", "3 hours, 45 minutes", or null
 *
 * @example
 * formatDurationLong(null)    // null
 * formatDurationLong(30)      // "< 1 minute"
 * formatDurationLong(3661)    // "1 hour, 1 minute"
 * formatDurationLong(90061)   // "1 day, 1 hour"
 */
export function formatDurationLong(seconds: number | null): string | null {
  if (seconds === null || !Number.isFinite(seconds) || seconds < 0) {
    return null
  }

  if (seconds < SECONDS_PER_MINUTE) {
    return '< 1 minute'
  }

  const days = Math.floor(seconds / SECONDS_PER_DAY)
  const hours = Math.floor((seconds % SECONDS_PER_DAY) / SECONDS_PER_HOUR)
  const minutes = Math.floor((seconds % SECONDS_PER_HOUR) / SECONDS_PER_MINUTE)

  const parts: string[] = []
  if (days > 0) parts.push(`${days} ${days === 1 ? 'day' : 'days'}`)
  if (hours > 0) parts.push(`${hours} ${hours === 1 ? 'hour' : 'hours'}`)
  if (days === 0 && minutes > 0)
    parts.push(`${minutes} ${minutes === 1 ? 'minute' : 'minutes'}`)

  return parts.join(', ')
}
