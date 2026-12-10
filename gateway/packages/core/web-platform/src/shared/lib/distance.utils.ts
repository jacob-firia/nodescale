// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Pure length conversion and formatting utilities.
 *
 * Mirrors temperature.utils.ts: a static factory bound to one unit choice,
 * wrapped by `useDistanceFormatter()` for live preference reactivity.
 *
 * All formatter inputs are CANONICAL WIRE UNITS: meters for `.m`. That is
 * what the API and CBOR model carry (features_desc.py). Unit conversion lives
 * only inside this module, never inside the data: rounding is a render-time
 * concern and must never be written back into state.
 */

export type LengthUnit = 'm' | 'ft'

/** One quantity kind bound to a display unit. */
export interface LinearUnitFormatter {
  /** Canonical value → numeric string in the bound unit (no suffix). '—' for nullish/NaN. Default decimal places are bound per sub-formatter (e.g. `.m` 2dp); pass `decimals` to override. */
  format: (canonical: number | null | undefined, decimals?: number) => string
  /** Canonical value → "value unit" string (e.g. "3.28 ft"). '—' for nullish/NaN. Default decimal places are bound per sub-formatter (e.g. `.m` 2dp); pass `decimals` to override. */
  display: (canonical: number | null | undefined, decimals?: number) => string
  /** Canonical value → number in the bound display unit (charts, gauges, input rendering). */
  convert: (canonical: number) => number
  /** Canonical value → number in the bound unit, rounded to the sub-formatter's default decimals (override via decimals). For full precision use convert. */
  convertRounded: (canonical: number, decimals?: number) => number
  /** Display-unit number (user-typed) → canonical value at full precision. */
  fromDisplay: (display: number) => number
  /** Unit label (e.g. "ft"). */
  unit: string
  /** decimalScale for NumberInput rendering in this unit. */
  inputDecimalScale: number
}

/** Exact NIST conversion: 1 ft = 0.3048 m (international foot, 1959). */
export const M_TO_FT = 1 / 0.3048

const DASH = '—'

function makeLinear(
  factor: number,
  unit: string,
  defaultDecimals: number,
  inputDecimalScale: number
): LinearUnitFormatter {
  const format = (
    canonical: number | null | undefined,
    decimals = defaultDecimals
  ): string => {
    if (
      canonical === null ||
      canonical === undefined ||
      Number.isNaN(canonical)
    )
      return DASH
    return (canonical * factor).toFixed(decimals)
  }
  return {
    format,
    display: (canonical, decimals = defaultDecimals) =>
      canonical === null || canonical === undefined || Number.isNaN(canonical)
        ? DASH
        : `${format(canonical, decimals)} ${unit}`,
    convert: canonical => canonical * factor,
    convertRounded: (canonical, decimals = defaultDecimals) =>
      Number((canonical * factor).toFixed(decimals)),
    fromDisplay: display => display / factor,
    unit,
    inputDecimalScale,
  }
}

/** Distance formatter bound to one LengthUnit; exposes per-quantity sub-formatters. */
export interface DistanceFormatter {
  /** Canonical meters (site geometry, elevation). */
  m: LinearUnitFormatter
  unitType: LengthUnit
}

export function makeStaticDistanceFormatter(
  unit: LengthUnit
): DistanceFormatter {
  if (unit === 'ft') {
    return {
      m: makeLinear(M_TO_FT, 'ft', 2, 2),
      unitType: 'ft',
    }
  }
  return {
    m: makeLinear(1, 'm', 2, 3),
    unitType: 'm',
  }
}
