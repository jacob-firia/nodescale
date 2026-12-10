// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, test, expect } from 'vitest'
import {
  getSeverityColor,
  BATTERY_TIERS,
  SYSTEM_HEALTH_TIERS,
  PROXIMITY_TIERS,
} from './severity-colors.constants'

describe('getSeverityColor', () => {
  test('returns nullColor for null', () => {
    expect(getSeverityColor(null, BATTERY_TIERS)).toBe('gray')
  })

  test('returns nullColor for undefined', () => {
    expect(getSeverityColor(undefined, BATTERY_TIERS)).toBe('gray')
  })

  test('returns custom nullColor when provided', () => {
    expect(getSeverityColor(null, BATTERY_TIERS, 'dimmed')).toBe('dimmed')
  })

  test('returns last tier color when below all thresholds', () => {
    const tiers = [{ min: 50, color: 'green' }] as const
    expect(getSeverityColor(10, tiers)).toBe('green')
  })

  test('returns nullColor for empty tiers', () => {
    expect(getSeverityColor(50, [], 'gray')).toBe('gray')
  })
})

describe('BATTERY_TIERS', () => {
  test('>=40 is green', () => {
    expect(getSeverityColor(40, BATTERY_TIERS)).toBe('green')
    expect(getSeverityColor(100, BATTERY_TIERS)).toBe('green')
  })

  test('>=20 and <40 is yellow', () => {
    expect(getSeverityColor(20, BATTERY_TIERS)).toBe('yellow')
    expect(getSeverityColor(39, BATTERY_TIERS)).toBe('yellow')
  })

  test('<20 is red', () => {
    expect(getSeverityColor(19, BATTERY_TIERS)).toBe('red')
    expect(getSeverityColor(0, BATTERY_TIERS)).toBe('red')
  })
})

describe('SYSTEM_HEALTH_TIERS', () => {
  test('>=75 is red (high usage = bad)', () => {
    expect(getSeverityColor(75, SYSTEM_HEALTH_TIERS)).toBe('red')
    expect(getSeverityColor(100, SYSTEM_HEALTH_TIERS)).toBe('red')
  })

  test('>=50 and <75 is yellow', () => {
    expect(getSeverityColor(50, SYSTEM_HEALTH_TIERS)).toBe('yellow')
    expect(getSeverityColor(74, SYSTEM_HEALTH_TIERS)).toBe('yellow')
  })

  test('<50 is green (low usage = good)', () => {
    expect(getSeverityColor(49, SYSTEM_HEALTH_TIERS)).toBe('green')
    expect(getSeverityColor(0, SYSTEM_HEALTH_TIERS)).toBe('green')
  })
})

describe('PROXIMITY_TIERS', () => {
  test('>=0.8 is red (near threshold)', () => {
    expect(getSeverityColor(0.8, PROXIMITY_TIERS)).toBe('red')
    expect(getSeverityColor(1.0, PROXIMITY_TIERS)).toBe('red')
  })

  test('>=0.5 and <0.8 is yellow', () => {
    expect(getSeverityColor(0.5, PROXIMITY_TIERS)).toBe('yellow')
    expect(getSeverityColor(0.79, PROXIMITY_TIERS)).toBe('yellow')
  })

  test('<0.5 is green (far from threshold)', () => {
    expect(getSeverityColor(0.49, PROXIMITY_TIERS)).toBe('green')
    expect(getSeverityColor(0, PROXIMITY_TIERS)).toBe('green')
  })
})
