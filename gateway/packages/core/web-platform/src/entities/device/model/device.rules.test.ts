// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from 'vitest'
import {
  getBatteryColor,
  getEffectiveBatterySoc,
  rssiToPercent,
  formatRssiWithPercent,
  getPercentBars,
  getPercentColorClass,
  getPercentQuality,
} from './device.rules'

describe('getBatteryColor', () => {
  it('returns gray for null SoC', () => {
    expect(getBatteryColor(null)).toBe('gray')
  })

  it('returns gray for undefined SoC', () => {
    expect(getBatteryColor(undefined)).toBe('gray')
  })

  it('returns green for SoC >= 40', () => {
    expect(getBatteryColor(40)).toBe('green')
    expect(getBatteryColor(100)).toBe('green')
  })

  it('returns yellow for SoC >= 20 and < 40', () => {
    expect(getBatteryColor(20)).toBe('yellow')
    expect(getBatteryColor(39)).toBe('yellow')
  })

  it('returns red for SoC < 20', () => {
    expect(getBatteryColor(19)).toBe('red')
    expect(getBatteryColor(0)).toBe('red')
  })
})

describe('getEffectiveBatterySoc', () => {
  it('returns null for null SoC', () => {
    expect(getEffectiveBatterySoc(null, 25.6)).toBeNull()
  })

  it('returns null for undefined SoC', () => {
    expect(getEffectiveBatterySoc(undefined, 25.6)).toBeNull()
  })

  it('returns 0 when voltage is 0V (battery absent)', () => {
    expect(getEffectiveBatterySoc(63, 0)).toBe(0)
    expect(getEffectiveBatterySoc(100, 0.0)).toBe(0)
  })

  it('returns 0 when voltage is below 0.5V threshold', () => {
    expect(getEffectiveBatterySoc(85, 0.1)).toBe(0)
    expect(getEffectiveBatterySoc(50, 0.49)).toBe(0)
  })

  it('returns original SoC when voltage is normal', () => {
    expect(getEffectiveBatterySoc(63, 25.6)).toBe(63)
    expect(getEffectiveBatterySoc(100, 29.0)).toBe(100)
    expect(getEffectiveBatterySoc(0, 20.0)).toBe(0)
  })

  it('returns original SoC when voltage is null (no voltage data)', () => {
    expect(getEffectiveBatterySoc(63, null)).toBe(63)
    expect(getEffectiveBatterySoc(63, undefined)).toBe(63)
  })
})

// ============================================================================
// rssiToPercent
// ============================================================================

describe('rssiToPercent', () => {
  it('returns null for null/undefined', () => {
    expect(rssiToPercent(null)).toBeNull()
    expect(rssiToPercent(undefined)).toBeNull()
  })

  it('returns 100 for RSSI above -10', () => {
    expect(rssiToPercent(-5)).toBe(100)
    expect(rssiToPercent(0)).toBe(100)
  })

  it('returns 100 at -10 boundary', () => {
    expect(rssiToPercent(-10)).toBe(100)
  })

  it('returns 10 for RSSI below -95', () => {
    expect(rssiToPercent(-100)).toBe(10)
    expect(rssiToPercent(-120)).toBe(10)
  })

  it('returns 10 at -95 boundary', () => {
    expect(rssiToPercent(-95)).toBe(10)
  })

  it('uses logarithmic curve (spot-check values from WiSUN spec)', () => {
    // log10(1 + 9x) curve compresses top, stretches bottom
    expect(rssiToPercent(-20)).toBe(96)
    expect(rssiToPercent(-40)).toBe(85)
    expect(rssiToPercent(-60)).toBe(71)
    expect(rssiToPercent(-75)).toBe(54)
    expect(rssiToPercent(-85)).toBe(38)
    expect(rssiToPercent(-90)).toBe(27)
  })
})

// ============================================================================
// formatRssiWithPercent
// ============================================================================

describe('formatRssiWithPercent', () => {
  it('returns em-dash for null', () => {
    expect(formatRssiWithPercent(null)).toBe('\u2014')
  })

  it('formats RSSI with derived percent', () => {
    expect(formatRssiWithPercent(-52.5)).toBe('-52 dBm (77%)')
  })

  it('formats strong signal', () => {
    expect(formatRssiWithPercent(-5)).toBe('-5 dBm (100%)')
  })

  it('returns em-dash for the no-reading sentinel, not a reading', () => {
    // -255 is meshRssi's firmware init value. Printing it as "-255 dBm (10%)"
    // claims a measurement that was never taken.
    expect(formatRssiWithPercent(-255)).toBe('—')
  })
})

// ============================================================================
// getPercentBars
// ============================================================================

describe('getPercentBars', () => {
  it('returns 0 for null/undefined', () => {
    expect(getPercentBars(null)).toBe(0)
    expect(getPercentBars(undefined)).toBe(0)
  })

  // Five bars only in the green grade, three or four in the fair grade, one
  // or two in the degraded grade, so the bar count never contradicts the colour.
  it('fills the bars by grade, strictly above each line', () => {
    expect(getPercentBars(100)).toBe(5)
    expect(getPercentBars(91)).toBe(5)
    expect(getPercentBars(90)).toBe(4)
    expect(getPercentBars(76)).toBe(4)
    expect(getPercentBars(75)).toBe(3)
    expect(getPercentBars(61)).toBe(3)
    expect(getPercentBars(60)).toBe(2)
    expect(getPercentBars(31)).toBe(2)
    expect(getPercentBars(30)).toBe(1)
    expect(getPercentBars(0)).toBe(1)
  })
})

// ============================================================================
// getPercentColorClass
// ============================================================================

describe('getPercentColorClass', () => {
  it('returns gray for null', () => {
    expect(getPercentColorClass(null)).toBe('gray.4')
  })

  it('grades with the mesh cut-offs: above 90 green, above 60 yellow', () => {
    expect(getPercentColorClass(91)).toBe('green.6')
    expect(getPercentColorClass(90)).toBe('yellow.6')
    expect(getPercentColorClass(61)).toBe('yellow.6')
    expect(getPercentColorClass(60)).toBe('red.6')
    expect(getPercentColorClass(0)).toBe('red.6')
  })
})

// ============================================================================
// getPercentQuality
// ============================================================================

describe('getPercentQuality', () => {
  it('returns Unknown for null', () => {
    expect(getPercentQuality(null)).toBe('Unknown')
  })

  it('names the grade with the mesh badge words', () => {
    expect(getPercentQuality(95)).toBe('Healthy')
    expect(getPercentQuality(90)).toBe('Fair')
    expect(getPercentQuality(61)).toBe('Fair')
    expect(getPercentQuality(60)).toBe('Degraded')
  })
})
