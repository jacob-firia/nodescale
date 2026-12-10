// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Pure adapters: demo API shapes → EnvTrendInput. Kept out of the container so
 * the shape-parsing (device selection, sample timing) is unit-testable without
 * React or a query client.
 */

import type { z } from 'zod'
import type {
  zEnvironmentTrendsResponse,
  zEnvSensorViewModel,
} from '@iot/web-platform/shared/api/generated/zod.gen'
import type { EnvReading, EnvThresholds } from './env-trend.vm'

/**
 * The adapters take the *parsed* payloads, so the container's validated data
 * is assignable without a cast.
 */
type EnvironmentTrendsResponse = z.output<typeof zEnvironmentTrendsResponse>
type EnvSensorViewModel = z.output<typeof zEnvSensorViewModel>

const HOUR_MS = 3_600_000

/** The first environmental sensor in the roster, or undefined when it has none. */
export function pickEnvSensor<T extends { readonly kind: string }>(
  items: readonly T[]
): T | undefined {
  return items.find(item => item.kind === 'env_sensor')
}

/** The alarm thresholds from the sensor's view model. */
export function toEnvThresholds(
  sensor: EnvSensorViewModel | undefined
): EnvThresholds {
  return {
    tempHighC: sensor?.tempHigh ?? null,
    tempLowC: sensor?.tempLow ?? null,
    humidityHighPct: sensor?.humHigh ?? null,
    humidityLowPct: sensor?.humLow ?? null,
  }
}

/**
 * Build the reading series from the gateway's recent samples (oldest first),
 * timed against `now`. With no samples yet, the view model's live reading is
 * the one point.
 */
export function toEnvReadings(
  trends: EnvironmentTrendsResponse | undefined,
  sensor: EnvSensorViewModel | undefined,
  now: number
): readonly EnvReading[] {
  const samples = trends?.samples ?? []
  if (samples.length > 0) {
    return samples.map(sample => ({
      hoursAgo: Math.max(0, (now - sample.at.valueOf()) / HOUR_MS),
      tempC: sample.airTemp ?? null,
      humidityPct: sample.humidity ?? null,
    }))
  }
  const tempC = sensor?.airTemp ?? null
  const humidityPct = sensor?.humidity ?? null
  if (tempC === null && humidityPct === null) return []
  return [{ hoursAgo: 0, tempC, humidityPct }]
}

/** The span the readings cover: the oldest one's age. */
export function periodHoursOf(
  readings: readonly EnvReading[]
): number | undefined {
  return readings[0]?.hoursAgo
}
