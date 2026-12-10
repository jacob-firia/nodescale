// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, test, expect } from 'vitest'
import { toLampStatus, toMeshSuccessRate } from './device-detail.rules'

describe('toLampStatus', () => {
  test('returns R for valid R', () => {
    expect(toLampStatus('R')).toBe('R')
  })

  test('returns Y for valid Y', () => {
    expect(toLampStatus('Y')).toBe('Y')
  })

  test('returns G for valid G', () => {
    expect(toLampStatus('G')).toBe('G')
  })

  test('returns Off for valid Off', () => {
    expect(toLampStatus('Off')).toBe('Off')
  })

  test('returns null for null', () => {
    expect(toLampStatus(null)).toBe(null)
  })

  test('returns null for empty string', () => {
    expect(toLampStatus('')).toBe(null)
  })

  test('returns null for unrecognised string', () => {
    expect(toLampStatus('invalid')).toBe(null)
  })

  test('returns null for lowercase r (case-sensitive)', () => {
    expect(toLampStatus('r')).toBe(null)
  })
})

// ─── toMeshSuccessRate ────────────────────────────────────────────────────────

describe('toMeshSuccessRate', () => {
  test('returns null when responseCount is null', () => {
    expect(toMeshSuccessRate(null, 100)).toBe(null)
  })

  test('returns null when pollCount is null', () => {
    expect(toMeshSuccessRate(90, null)).toBe(null)
  })

  test('returns null when responseCount is undefined', () => {
    expect(toMeshSuccessRate(undefined, 100)).toBe(null)
  })

  test('returns null when pollCount is undefined', () => {
    expect(toMeshSuccessRate(90, undefined)).toBe(null)
  })

  test('returns null when pollCount is zero (avoid divide by zero)', () => {
    expect(toMeshSuccessRate(0, 0)).toBe(null)
  })

  test('returns formatted percentage for perfect response rate', () => {
    expect(toMeshSuccessRate(100, 100)).toBe('100')
  })

  test('returns formatted percentage rounded to whole number', () => {
    expect(toMeshSuccessRate(95, 100)).toBe('95')
  })

  test('returns rounded percentage for fractional result', () => {
    // 90 / 95 = 94.736... → "95" (Math rounds up at .5)
    expect(toMeshSuccessRate(90, 95)).toBe('95')
  })

  test('returns "0" when response count is zero but poll count is nonzero', () => {
    expect(toMeshSuccessRate(0, 100)).toBe('0')
  })
})
