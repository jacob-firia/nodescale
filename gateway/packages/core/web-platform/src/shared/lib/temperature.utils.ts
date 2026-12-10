// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Pure temperature conversion and formatting utilities.
 *
 * Kept apart from the useTemperatureFormatter hook so they can be
 * unit-tested without React dependencies.
 */

export type TemperatureUnit = 'C' | 'F'

/**
 * The unit string a spec and the gateway give a temperature: degrees Celsius,
 * the one unit temperatures travel in.
 */
export const CELSIUS_UNIT = '°C'

/**
 * Whether a served unit is a temperature, so a value in it is shown in the
 * site's temperature unit rather than as it is.
 */
export function isTemperatureUnit(unit: string | null | undefined): boolean {
  return unit === CELSIUS_UNIT
}

/**
 * Display-ready temperature formatter bound to a single unit choice.
 *
 * Returned by `useTemperatureFormatter()` (live, reactive to user prefs)
 * and `makeStaticFormatter()` (deterministic, for presenters / tests /
 * any non-React caller).
 *
 * All `format` / `display` / `convert` inputs are Celsius — that is the
 * one and only canonical unit on the wire and in domain models. Unit
 * conversion lives only inside this object, never inside the data.
 */
export interface TemperatureFormatter {
  /** Format Celsius value as a numeric string in the bound unit (e.g., "77.0"). */
  format: (celsius: number | null | undefined) => string
  /** Format Celsius value with unit suffix (e.g., "77.0°F"). */
  display: (celsius: number | null | undefined) => string
  /** Convert a Celsius value into the bound unit, returning a number for callers that need to apply custom decimal/spacing rules (charts, presenters with NBSP, etc.). */
  convert: (celsius: number) => number
  /** Inverse of `convert`: a temperature typed in the bound unit, back to °C at full precision. */
  fromDisplay: (display: number) => number
  /**
   * Convert a temperature *difference* in °C — the gap between two sensors,
   * or a rate in °C/min — into the bound unit. A difference has no zero
   * point to shift, so only the scale applies: 10 °C apart is 18 °F apart.
   * Using `convert` here would add 32 and read 50 °F.
   */
  convertDelta: (celsiusDelta: number) => number
  /** Inverse of `convertDelta`: a difference typed in the bound unit, back to °C. */
  fromDisplayDelta: (displayDelta: number) => number
  /** Format a °C difference with its unit, like `display` (e.g. a 10 °C gap → "18.0°F"). */
  displayDelta: (celsiusDelta: number | null | undefined) => string
  /** Unit symbol (e.g., "°F"). */
  unit: string
  /** Unit type for conditional logic. */
  unitType: TemperatureUnit
  /** Convert Celsius temperature values inside an arbitrary string (e.g., alarm message). */
  convertAlarmText: (text: string) => string
}

/** Convert a Celsius value to Fahrenheit. */
export function celsiusToFahrenheit(celsius: number): number {
  return (celsius * 9) / 5 + 32
}

/** Convert a Fahrenheit value to Celsius. */
function fahrenheitToCelsius(fahrenheit: number): number {
  return ((fahrenheit - 32) * 5) / 9
}

/** Size of one °C in °F. Differences and rates convert by this alone. */
const FAHRENHEIT_PER_CELSIUS = 9 / 5

/**
 * Regex to match temperature values in Celsius within text.
 * Matches patterns like "25°C", "25.5C", "25 °C", etc.
 */
export const CELSIUS_TEMP_REGEX =
  /(\d+(?:\.\d+)?)\s*[°º\u00B0\u00BA]?C(?=\s|\/|$|,|\.|\))/gi

/**
 * Format a Celsius temperature as a numeric string in the target unit.
 * Returns '-' for null/undefined input.
 */
export function formatTemperature(
  celsius: number | null | undefined,
  unit: TemperatureUnit
): string {
  if (celsius === null || celsius === undefined) return '—'
  const value = unit === 'F' ? celsiusToFahrenheit(celsius) : celsius
  return value.toFixed(1)
}

/**
 * Format a Celsius temperature with its unit suffix (e.g. "77.0°F").
 * Returns '—' for null/undefined input.
 */
export function displayTemperature(
  celsius: number | null | undefined,
  unit: TemperatureUnit
): string {
  if (celsius === null || celsius === undefined) return '—'
  const unitSymbol = unit === 'F' ? '°F' : '°C'
  return `${formatTemperature(celsius, unit)}${unitSymbol}`
}

/**
 * Replace Celsius temperature references in alarm text with Fahrenheit equivalents.
 * Only converts when unit is 'F'; returns text unchanged for Celsius.
 */
export function convertAlarmText(text: string, unit: TemperatureUnit): string {
  if (unit !== 'F') return text
  return text.replace(CELSIUS_TEMP_REGEX, (_, tempValue: string) => {
    const celsius = parseFloat(tempValue)
    const fahrenheit = celsiusToFahrenheit(celsius)
    return `${fahrenheit.toFixed(1)}°F`
  })
}

/**
 * Build a TemperatureFormatter bound to a fixed unit, with no React
 * dependency. Used by `useTemperatureFormatter` (which wraps it with
 * the live preference) and by tests / presenters that need a formatter
 * outside a render tree.
 */
export function makeStaticFormatter(
  unit: TemperatureUnit
): TemperatureFormatter {
  return {
    format: celsius => formatTemperature(celsius, unit),
    display: celsius => displayTemperature(celsius, unit),
    convert: celsius => (unit === 'F' ? celsiusToFahrenheit(celsius) : celsius),
    fromDisplay: value => (unit === 'F' ? fahrenheitToCelsius(value) : value),
    convertDelta: delta =>
      unit === 'F' ? delta * FAHRENHEIT_PER_CELSIUS : delta,
    fromDisplayDelta: delta =>
      unit === 'F' ? delta / FAHRENHEIT_PER_CELSIUS : delta,
    displayDelta: delta => {
      if (delta === null || delta === undefined) return '—'
      const value = unit === 'F' ? delta * FAHRENHEIT_PER_CELSIUS : delta
      return `${value.toFixed(1)}${unit === 'F' ? '°F' : '°C'}`
    },
    unit: unit === 'F' ? '°F' : '°C',
    unitType: unit,
    convertAlarmText: text => convertAlarmText(text, unit),
  }
}

/**
 * Get thermal color based on temperature relative to threshold.
 * Returns a Mantine color token string.
 */
export function getTemperatureColorClass(
  temp: number | null | undefined,
  threshold?: number
): string {
  if (temp === null || temp === undefined) return 'gray.4'
  if (!threshold) return 'dimmed'

  const margin = temp - threshold
  if (margin >= 0) return 'thermal-critical.5'
  if (margin >= -5) return 'thermal-warning.5'
  if (margin >= -10) return 'thermal-caution.5'
  return 'thermal-normal.5'
}
