// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Measurement-system preset — a front-end convenience over the independent
 * display-unit fields.
 *
 * The gateway stores the temperature and length units independently; this
 * module composes a single "system" choice on top so the Display settings can
 * offer a one-click Metric/Imperial preset that writes both at once. The
 * `custom` system is derived, never written: it's the state of any combination
 * that doesn't match a clean preset. A product whose packs add a display unit
 * extends the presets with it.
 */

import type { DisplayUnits } from '@iot/web-platform/app/stores'

export type MeasurementSystem = 'metric' | 'imperial' | 'custom'

/** The two clean presets. `custom` has no canonical units — it's derived. */
export const MEASUREMENT_SYSTEM_PRESETS = {
  metric: { temperatureUnit: 'C', lengthUnit: 'm' },
  imperial: { temperatureUnit: 'F', lengthUnit: 'ft' },
} satisfies Record<Exclude<MeasurementSystem, 'custom'>, DisplayUnits>

/**
 * Resolve which system a pair of units represents. Anything that isn't an
 * exact Metric or Imperial match is `custom` (the indicator state, not a
 * selection).
 */
export function detectMeasurementSystem(
  units: DisplayUnits
): MeasurementSystem {
  const { temperatureUnit, lengthUnit } = units
  if (temperatureUnit === 'C' && lengthUnit === 'm') return 'metric'
  if (temperatureUnit === 'F' && lengthUnit === 'ft') return 'imperial'
  return 'custom'
}
