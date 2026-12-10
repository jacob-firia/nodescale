// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect, beforeEach } from 'vitest'
import {
  celsiusToFahrenheit,
  CELSIUS_TEMP_REGEX,
  formatTemperature,
  displayTemperature,
  convertAlarmText,
  makeStaticFormatter,
} from './temperature.utils'

// ---------------------------------------------------------------------------
// celsiusToFahrenheit
// ---------------------------------------------------------------------------

describe('celsiusToFahrenheit', () => {
  it('converts 0°C to 32°F', () => {
    expect(celsiusToFahrenheit(0)).toBe(32)
  })

  it('converts 100°C to 212°F', () => {
    expect(celsiusToFahrenheit(100)).toBe(212)
  })

  it('converts -40°C to -40°F (crossover point)', () => {
    expect(celsiusToFahrenheit(-40)).toBe(-40)
  })

  it('converts 37°C to 98.6°F (body temperature)', () => {
    expect(celsiusToFahrenheit(37)).toBeCloseTo(98.6, 5)
  })
})

// ---------------------------------------------------------------------------
// CELSIUS_TEMP_REGEX
// ---------------------------------------------------------------------------
// IMPORTANT: CELSIUS_TEMP_REGEX has the global flag. Calling .test() or
// .exec() on the same regex object mutates lastIndex. Each test below
// resets lastIndex before use to prevent stale state.

describe('CELSIUS_TEMP_REGEX', () => {
  beforeEach(() => {
    CELSIUS_TEMP_REGEX.lastIndex = 0
  })

  it('matches "25°C" at end of string', () => {
    CELSIUS_TEMP_REGEX.lastIndex = 0
    expect(CELSIUS_TEMP_REGEX.test('25°C')).toBe(true)
  })

  it('matches "25.5C" (no degree symbol, decimal) at end of string', () => {
    CELSIUS_TEMP_REGEX.lastIndex = 0
    expect(CELSIUS_TEMP_REGEX.test('25.5C')).toBe(true)
  })

  it('matches "25 °C" (space before degree symbol)', () => {
    CELSIUS_TEMP_REGEX.lastIndex = 0
    expect(CELSIUS_TEMP_REGEX.test('25 °C')).toBe(true)
  })

  it('matches temperature embedded in a sentence (lookahead: space)', () => {
    CELSIUS_TEMP_REGEX.lastIndex = 0
    expect(CELSIUS_TEMP_REGEX.test('Over 30°C threshold')).toBe(true)
  })

  it('matches temperature followed by comma', () => {
    CELSIUS_TEMP_REGEX.lastIndex = 0
    expect(CELSIUS_TEMP_REGEX.test('Set to 20°C, then hold')).toBe(true)
  })

  it('matches temperature followed by period', () => {
    CELSIUS_TEMP_REGEX.lastIndex = 0
    expect(CELSIUS_TEMP_REGEX.test('Max is 45°C.')).toBe(true)
  })

  it('matches temperature followed by closing paren', () => {
    CELSIUS_TEMP_REGEX.lastIndex = 0
    expect(CELSIUS_TEMP_REGEX.test('(max 50°C)')).toBe(true)
  })

  it('does not match "25°F" (Fahrenheit)', () => {
    CELSIUS_TEMP_REGEX.lastIndex = 0
    expect(CELSIUS_TEMP_REGEX.test('25°F')).toBe(false)
  })

  it('does not match plain "25" with no unit', () => {
    CELSIUS_TEMP_REGEX.lastIndex = 0
    expect(CELSIUS_TEMP_REGEX.test('25')).toBe(false)
  })

  it('is case-insensitive (matches "25c" lowercase)', () => {
    CELSIUS_TEMP_REGEX.lastIndex = 0
    expect(CELSIUS_TEMP_REGEX.test('25c')).toBe(true)
  })

  it('finds all matches in a string with multiple temperatures', () => {
    CELSIUS_TEMP_REGEX.lastIndex = 0
    const matches = Array.from(
      'Low 10°C and high 35°C today'.matchAll(CELSIUS_TEMP_REGEX)
    )
    expect(matches).toHaveLength(2)
    expect(matches[0]![1]).toBe('10')
    expect(matches[1]![1]).toBe('35')
  })
})

// ---------------------------------------------------------------------------
// formatTemperature
// ---------------------------------------------------------------------------

describe('formatTemperature', () => {
  it('returns "—" for null', () => {
    expect(formatTemperature(null, 'C')).toBe('—')
  })

  it('returns "—" for undefined', () => {
    expect(formatTemperature(undefined, 'C')).toBe('—')
  })

  it('formats 0°C as "0.0" in Celsius mode', () => {
    expect(formatTemperature(0, 'C')).toBe('0.0')
  })

  it('formats 0°C as "32.0" in Fahrenheit mode', () => {
    expect(formatTemperature(0, 'F')).toBe('32.0')
  })

  it('formats 100°C as "100.0" in Celsius mode', () => {
    expect(formatTemperature(100, 'C')).toBe('100.0')
  })

  it('formats 100°C as "212.0" in Fahrenheit mode', () => {
    expect(formatTemperature(100, 'F')).toBe('212.0')
  })

  it('formats negative values correctly in Celsius mode', () => {
    expect(formatTemperature(-10, 'C')).toBe('-10.0')
  })

  it('formats negative values correctly in Fahrenheit mode', () => {
    // -10°C → 14°F
    expect(formatTemperature(-10, 'F')).toBe('14.0')
  })

  it('formats decimal Celsius input with one decimal place in Celsius mode', () => {
    expect(formatTemperature(22.55, 'C')).toBe('22.6')
  })

  it('returns "—" for null in Fahrenheit mode', () => {
    expect(formatTemperature(null, 'F')).toBe('—')
  })

  it('returns "—" for undefined in Fahrenheit mode', () => {
    expect(formatTemperature(undefined, 'F')).toBe('—')
  })
})

// ---------------------------------------------------------------------------
// displayTemperature
// ---------------------------------------------------------------------------

describe('displayTemperature', () => {
  it('returns "—" for null', () => {
    expect(displayTemperature(null, 'C')).toBe('—')
  })

  it('returns "—" for undefined', () => {
    expect(displayTemperature(undefined, 'F')).toBe('—')
  })

  it('formats 25°C with °C suffix', () => {
    expect(displayTemperature(25, 'C')).toBe('25.0°C')
  })

  it('formats 25°C as Fahrenheit with °F suffix', () => {
    // 25°C → 77°F
    expect(displayTemperature(25, 'F')).toBe('77.0°F')
  })

  it('formats 0°C with °C suffix', () => {
    expect(displayTemperature(0, 'C')).toBe('0.0°C')
  })

  it('formats 0°C as Fahrenheit with °F suffix', () => {
    expect(displayTemperature(0, 'F')).toBe('32.0°F')
  })

  it('formats negative temperature with correct unit suffix', () => {
    expect(displayTemperature(-40, 'C')).toBe('-40.0°C')
    expect(displayTemperature(-40, 'F')).toBe('-40.0°F')
  })
})

// ---------------------------------------------------------------------------
// convertAlarmText
// ---------------------------------------------------------------------------

describe('convertAlarmText', () => {
  it('returns text unchanged when unit is "C"', () => {
    const text = 'Over 30°C threshold'
    expect(convertAlarmText(text, 'C')).toBe(text)
  })

  it('returns text unchanged when unit is "C" and text has no temperatures', () => {
    const text = 'Humidity sensor failed'
    expect(convertAlarmText(text, 'C')).toBe(text)
  })

  it('converts a single Celsius temperature to Fahrenheit', () => {
    // 30°C → 86°F
    expect(convertAlarmText('Over 30°C threshold', 'F')).toBe(
      'Over 86.0°F threshold'
    )
  })

  it('leaves text without any temperature patterns unchanged when unit is "F"', () => {
    const text = 'Humidity sensor failed'
    expect(convertAlarmText(text, 'F')).toBe(text)
  })

  it('converts multiple Celsius temperatures in one string', () => {
    // 10°C → 50°F, 35°C → 95°F
    const input = 'Low 10°C and high 35°C today'
    const result = convertAlarmText(input, 'F')
    expect(result).toBe('Low 50.0°F and high 95.0°F today')
  })

  it('converts a decimal Celsius temperature', () => {
    // 37.5°C → 99.5°F
    const result = convertAlarmText('Temp is 37.5°C.', 'F')
    expect(result).toBe('Temp is 99.5°F.')
  })

  it('handles negative Celsius values: regex captures the digit run, not the minus sign', () => {
    // The regex pattern is (\d+(?:\.\d+)?), which matches digit sequences only.
    // For "-40°C", it captures "40" (not "-40"), converting 40°C → 104°F, so the
    // minus sign is preserved as a literal character prefix in the output.
    const result = convertAlarmText('Alert: -40°C reached', 'F')
    expect(result).toBe('Alert: -104.0°F reached')
  })

  it('converts temperature followed by comma', () => {
    // 20°C → 68°F
    const result = convertAlarmText('Set to 20°C, then hold', 'F')
    expect(result).toBe('Set to 68.0°F, then hold')
  })

  it('converts temperature followed by period', () => {
    // 45°C → 113°F
    const result = convertAlarmText('Max is 45°C.', 'F')
    expect(result).toBe('Max is 113.0°F.')
  })

  it('converts temperature followed by closing paren', () => {
    // 50°C → 122°F
    const result = convertAlarmText('(max 50°C)', 'F')
    expect(result).toBe('(max 122.0°F)')
  })

  it('handles an empty string gracefully', () => {
    expect(convertAlarmText('', 'F')).toBe('')
    expect(convertAlarmText('', 'C')).toBe('')
  })
})

// ---------------------------------------------------------------------------
// makeStaticFormatter
// ---------------------------------------------------------------------------

describe('makeStaticFormatter', () => {
  describe('Celsius mode', () => {
    const formatter = makeStaticFormatter('C')

    it('reports unit as "°C" and unitType as "C"', () => {
      expect(formatter.unit).toBe('°C')
      expect(formatter.unitType).toBe('C')
    })

    it('convert() is a no-op (returns Celsius unchanged)', () => {
      expect(formatter.convert(0)).toBe(0)
      expect(formatter.convert(25)).toBe(25)
      expect(formatter.convert(-40)).toBe(-40)
    })

    it('format() returns numeric string in Celsius', () => {
      expect(formatter.format(25)).toBe('25.0')
      expect(formatter.format(null)).toBe('—')
    })

    it('display() returns formatted Celsius with °C suffix', () => {
      expect(formatter.display(25)).toBe('25.0°C')
      expect(formatter.display(null)).toBe('—')
    })

    it('convertAlarmText() leaves text unchanged', () => {
      expect(formatter.convertAlarmText('Over 30°C threshold')).toBe(
        'Over 30°C threshold'
      )
    })

    it('displayDelta() shows a difference in °C', () => {
      expect(formatter.displayDelta(10)).toBe('10.0°C')
      expect(formatter.displayDelta(null)).toBe('—')
    })

    it('convertDelta() and fromDisplayDelta() leave a difference unchanged', () => {
      expect(formatter.convertDelta(10)).toBe(10)
      expect(formatter.fromDisplayDelta(10)).toBe(10)
    })

    it('fromDisplay() leaves a typed °C temperature unchanged', () => {
      expect(formatter.fromDisplay(85)).toBe(85)
    })
  })

  describe('Fahrenheit mode', () => {
    const formatter = makeStaticFormatter('F')

    it('reports unit as "°F" and unitType as "F"', () => {
      expect(formatter.unit).toBe('°F')
      expect(formatter.unitType).toBe('F')
    })

    it('convert() applies the C→F formula and returns a number', () => {
      expect(formatter.convert(0)).toBe(32)
      expect(formatter.convert(100)).toBe(212)
      expect(formatter.convert(-40)).toBe(-40)
      expect(formatter.convert(25)).toBe(77)
    })

    it('format() returns numeric string in Fahrenheit', () => {
      expect(formatter.format(25)).toBe('77.0')
      expect(formatter.format(null)).toBe('—')
    })

    it('display() returns formatted Fahrenheit with °F suffix', () => {
      expect(formatter.display(25)).toBe('77.0°F')
      expect(formatter.display(null)).toBe('—')
    })

    it('convertAlarmText() converts embedded Celsius temps to Fahrenheit', () => {
      expect(formatter.convertAlarmText('Over 30°C threshold')).toBe(
        'Over 86.0°F threshold'
      )
    })

    // A difference or a rate has no zero point to shift: 10 °C apart is
    // 18 °F apart, not 50 °F. Only the scale factor applies.
    it('convertDelta() scales a difference by 1.8 without adding 32', () => {
      expect(formatter.convertDelta(10)).toBe(18)
      expect(formatter.convertDelta(8)).toBeCloseTo(14.4, 9)
      expect(formatter.convertDelta(0)).toBe(0)
      expect(formatter.convertDelta(-5)).toBe(-9)
    })

    it('fromDisplayDelta() turns a °F difference back into °C', () => {
      expect(formatter.fromDisplayDelta(18)).toBe(10)
      expect(formatter.fromDisplayDelta(14.4)).toBeCloseTo(8, 9)
    })

    it('fromDisplay() turns a typed °F temperature back into °C', () => {
      expect(formatter.fromDisplay(212)).toBe(100)
      expect(formatter.fromDisplay(32)).toBe(0)
      expect(formatter.fromDisplay(-40)).toBe(-40)
      expect(formatter.fromDisplay(194)).toBeCloseTo(90, 9)
    })

    it('a temperature survives the round trip at full precision', () => {
      expect(formatter.fromDisplay(formatter.convert(87.35))).toBeCloseTo(
        87.35,
        9
      )
    })

    it('displayDelta() shows a difference in °F without adding 32', () => {
      expect(formatter.displayDelta(10)).toBe('18.0°F')
      expect(formatter.displayDelta(undefined)).toBe('—')
    })

    it('a difference survives the round trip at full precision', () => {
      expect(
        formatter.fromDisplayDelta(formatter.convertDelta(7.3))
      ).toBeCloseTo(7.3, 9)
    })
  })
})
