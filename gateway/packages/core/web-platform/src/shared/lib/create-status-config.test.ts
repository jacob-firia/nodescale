// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, test, expect } from 'vitest'
import { createStatusConfig } from './create-status-config'

type TestKey = 'A' | 'B' | 'C'

const TEST_CONFIG = {
  A: { color: 'red', label: 'Alpha', extra: 1 },
  B: { color: 'green', label: 'Beta', extra: 2 },
  C: { color: 'blue', label: 'Charlie', extra: 3 },
} as const

describe('createStatusConfig (without byNumber)', () => {
  const result = createStatusConfig<TestKey, (typeof TEST_CONFIG)[TestKey]>({
    config: TEST_CONFIG,
  })

  test('config is same reference', () => {
    expect(result.config).toBe(TEST_CONFIG)
  })

  test('getColor returns correct color', () => {
    expect(result.getColor('A')).toBe('red')
    expect(result.getColor('B')).toBe('green')
    expect(result.getColor('C')).toBe('blue')
  })

  test('getLabel returns correct label', () => {
    expect(result.getLabel('A')).toBe('Alpha')
    expect(result.getLabel('B')).toBe('Beta')
    expect(result.getLabel('C')).toBe('Charlie')
  })

  test('getEntry returns full entry with extra fields', () => {
    expect(result.getEntry('A')).toEqual({
      color: 'red',
      label: 'Alpha',
      extra: 1,
    })
  })

  test('labels map is complete', () => {
    expect(result.labels).toEqual({
      A: 'Alpha',
      B: 'Beta',
      C: 'Charlie',
    })
  })

  test('getByNumber is not present on result', () => {
    expect('getByNumber' in result).toBe(false)
    expect('byNumber' in result).toBe(false)
  })

  test('hasKey returns true for known keys', () => {
    expect(result.hasKey('A')).toBe(true)
    expect(result.hasKey('B')).toBe(true)
    expect(result.hasKey('C')).toBe(true)
  })

  test('hasKey returns false for unknown or empty strings', () => {
    expect(result.hasKey('Z')).toBe(false)
    expect(result.hasKey('a')).toBe(false)
    expect(result.hasKey('')).toBe(false)
  })

  test('getLabelOr returns the mapped label for known keys', () => {
    expect(result.getLabelOr('A', 'Unknown')).toBe('Alpha')
    expect(result.getLabelOr('B', 'Unknown')).toBe('Beta')
    expect(result.getLabelOr('C', 'Unknown')).toBe('Charlie')
  })

  test('getLabelOr returns the fallback for unknown, null, or undefined keys', () => {
    expect(result.getLabelOr('Z', 'Unknown')).toBe('Unknown')
    expect(result.getLabelOr('', 'Unknown')).toBe('Unknown')
    expect(result.getLabelOr(null, 'Unknown')).toBe('Unknown')
    expect(result.getLabelOr(undefined, 'Unknown')).toBe('Unknown')
  })
})

describe('createStatusConfig (with byNumber)', () => {
  const BY_NUMBER: Record<number, TestKey> = { 0: 'A', 1: 'B', 2: 'C' }

  const result = createStatusConfig<TestKey, (typeof TEST_CONFIG)[TestKey]>({
    config: TEST_CONFIG,
    byNumber: BY_NUMBER,
  })

  test('config is same reference', () => {
    expect(result.config).toBe(TEST_CONFIG)
  })

  test('byNumber is same reference', () => {
    expect(result.byNumber).toBe(BY_NUMBER)
  })

  test('getByNumber maps known numbers', () => {
    expect(result.getByNumber(0)).toBe('A')
    expect(result.getByNumber(1)).toBe('B')
    expect(result.getByNumber(2)).toBe('C')
  })

  test('getByNumber returns undefined for unknown numbers', () => {
    expect(result.getByNumber(99)).toBeUndefined()
  })

  test('base helpers still work', () => {
    expect(result.getColor('A')).toBe('red')
    expect(result.getLabel('B')).toBe('Beta')
    expect(result.getEntry('C').extra).toBe(3)
  })

  test('labels map is complete', () => {
    expect(result.labels).toEqual({
      A: 'Alpha',
      B: 'Beta',
      C: 'Charlie',
    })
  })
})
