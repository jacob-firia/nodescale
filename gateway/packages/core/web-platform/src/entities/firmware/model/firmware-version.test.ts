// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, test } from 'vitest'
import { compareVersions, runsVersion } from './firmware-version'

describe('compareVersions', () => {
  test('returns negative when a is less than b', () => {
    expect(compareVersions('1.0.0', '2.0.0')).toBeLessThan(0)
  })

  test('returns positive when a is greater than b', () => {
    expect(compareVersions('2.0.0', '1.0.0')).toBeGreaterThan(0)
  })

  test('returns zero when versions are equal', () => {
    expect(compareVersions('1.2.3', '1.2.3')).toBe(0)
  })

  test('compares minor version correctly', () => {
    expect(compareVersions('1.2.0', '1.1.0')).toBeGreaterThan(0)
    expect(compareVersions('1.1.0', '1.2.0')).toBeLessThan(0)
  })

  test('compares patch version correctly', () => {
    expect(compareVersions('1.0.1', '1.0.0')).toBeGreaterThan(0)
  })

  test('handles partial version strings of different lengths', () => {
    // '1.0' vs '1.0.0' — missing parts default to 0
    expect(compareVersions('1.0', '1.0.0')).toBe(0)
  })

  test('handles single-segment versions', () => {
    expect(compareVersions('2', '1')).toBeGreaterThan(0)
    expect(compareVersions('1', '2')).toBeLessThan(0)
  })

  test('compares bundle versions numerically within one application', () => {
    expect(
      compareVersions('envsensor@0.10.0', 'envsensor@0.3.0')
    ).toBeGreaterThan(0)
    expect(compareVersions('envsensor@0.3.0', 'envsensor@0.3.0')).toBe(0)
  })

  test('orders bundles of different applications by name', () => {
    expect(compareVersions('alpha@9.0', 'beta@1.0')).toBeLessThan(0)
  })

  test('compares non-numeric version segments as text, not NaN', () => {
    expect(compareVersions('1.0-rc2', '1.0-rc1')).toBeGreaterThan(0)
    expect(Number.isNaN(compareVersions('1.0-rc1', '1.0.1'))).toBe(false)
  })
})

describe('runsVersion', () => {
  test('an image version reported as a number runs its target', () => {
    expect(runsVersion(0.9, '0.9')).toBe(true)
    expect(runsVersion(1, '1.0')).toBe(true)
    expect(runsVersion(0.9, '1.0')).toBe(false)
  })

  test('a bundle runs when app.cur is the target', () => {
    expect(runsVersion('envsensor@0.3.0', 'envsensor@0.3.0')).toBe(true)
    expect(runsVersion('envsensor@0.2.0', 'envsensor@0.3.0')).toBe(false)
  })

  test('nothing reported runs nothing', () => {
    expect(runsVersion(null, '1.0')).toBe(false)
    expect(runsVersion(undefined, '1.0')).toBe(false)
    expect(runsVersion('', 'envsensor@0.3.0')).toBe(false)
  })
})
