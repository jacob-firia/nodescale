// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'

import { naturalCompare } from './natural-compare'

describe('naturalCompare', () => {
  it('orders embedded numbers by value, not by character', () => {
    const names = ['N-10', 'N-2', 'N-1']

    expect([...names].sort(naturalCompare)).toEqual(['N-1', 'N-2', 'N-10'])
  })

  it('keeps double-digit rows past single-digit ones beyond ten', () => {
    const names = ['N-100', 'N-20', 'N-3']

    expect([...names].sort(naturalCompare)).toEqual([
      'N-3',
      'N-20',
      'N-100',
    ])
  })

  it('orders multi-segment Block-Row names segment by segment', () => {
    const names = ['WP-A3R10', 'WP-A3R2', 'WP-A10R1', 'WP-A2R1']

    expect([...names].sort(naturalCompare)).toEqual([
      'WP-A2R1',
      'WP-A3R2',
      'WP-A3R10',
      'WP-A10R1',
    ])
  })

  it('ignores case so a lowercase name is not exiled to the end', () => {
    const names = ['beta', 'Alpha', 'gamma']

    expect([...names].sort(naturalCompare)).toEqual(['Alpha', 'beta', 'gamma'])
  })

  it('reverses cleanly for descending sorts', () => {
    const names = ['N-2', 'N-10', 'N-1']

    expect([...names].sort((a, b) => naturalCompare(b, a))).toEqual([
      'N-10',
      'N-2',
      'N-1',
    ])
  })

  it('returns 0 for names that differ only by case', () => {
    expect(naturalCompare('N-1', 'n-1')).toBe(0)
  })

  it('sorts a name without digits normally', () => {
    expect(naturalCompare('North Station', 'South Station')).toBeLessThan(0)
  })
})
