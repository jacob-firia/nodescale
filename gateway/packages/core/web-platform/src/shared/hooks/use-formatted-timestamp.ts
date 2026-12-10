// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { Timestamp } from '../lib/timestamp'
import type { TimestampFormat } from '../lib/timestamp'
import { useTimezoneStore } from '../../app/stores/timezone-store'

/**
 * Returns a formatted string for a Timestamp, automatically reformatting when
 * the site timezone changes.
 *
 * Subscribes to the timezone Zustand store so that React re-renders this
 * component when SettingsBootstrap applies the gateway's configured timezone.
 * The timezone subscription value is intentionally unused — it exists only to
 * schedule a re-render, after which ts.format(kind) reads the now-correct
 * module-level currentTimezone.
 *
 * Use in any .tsx component render body that needs to display a Timestamp.
 * For presenter files (.ts), test utilities, and Recharts callbacks, the
 * sync Timestamp.format() API is still correct.
 */
export function useFormattedTimestamp(
  ts: Timestamp | null | undefined,
  kind: TimestampFormat
): string | null {
  // Subscribe to timezone store so React re-renders this component when
  // the site timezone changes. The returned value is intentionally unused.
  useTimezoneStore(state => state.timezone)
  return ts?.format(kind) ?? null
}
