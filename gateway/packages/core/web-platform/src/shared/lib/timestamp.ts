// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Re-export of the canonical Timestamp class from @iot/ui.
 *
 * The class lives in @iot/ui so the UI kits' components and the apps
 * share a single class identity — TypeScript brands classes by source
 * location, so a duplicated definition would produce incompatible types
 * across package boundaries. This package's own files import it from here;
 * the generated client imports @iot/ui's directly (scripts/wrap-timestamps.mjs).
 */
export {
  Timestamp,
  setCurrentTimezone,
  getCurrentTimezone,
  getBrowserTimezone,
  formatChartTick,
  fromSiteWallClock,
  siteMidnightToday,
  relativeFromEpochMs,
} from '@iot/ui/shared/lib/timestamp'
export type { TimestampFormat } from '@iot/ui/shared/lib/timestamp'
