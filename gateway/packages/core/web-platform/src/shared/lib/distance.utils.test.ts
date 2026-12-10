// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import { M_TO_FT, makeStaticDistanceFormatter } from './distance.utils'

describe('makeStaticDistanceFormatter', () => {
  it('passes meters through unchanged in metric mode', () => {
    const f = makeStaticDistanceFormatter('m')
    expect(f.m.convert(5)).toBe(5)
    expect(f.m.display(5)).toBe('5.00 m')
  })

  it('converts to imperial in ft mode', () => {
    const f = makeStaticDistanceFormatter('ft')
    expect(f.m.convert(1)).toBeCloseTo(M_TO_FT, 6)
    expect(f.m.display(1)).toBe('3.28 ft')
  })

  it('honors an explicit decimals override', () => {
    expect(makeStaticDistanceFormatter('m').m.display(1.2345, 1)).toBe('1.2 m')
    expect(makeStaticDistanceFormatter('m').m.format(1.2345, 3)).toBe('1.234')
  })

  it('returns the em-dash sentinel for nullish/NaN input', () => {
    const f = makeStaticDistanceFormatter('m')
    expect(f.m.display(null)).toBe('—')
    expect(f.m.format(undefined)).toBe('—')
    expect(f.m.display(Number.NaN)).toBe('—')
  })

  it('round-trips a typed feet value losslessly (never-snap invariant)', () => {
    const ft = makeStaticDistanceFormatter('ft').m
    const canonical = ft.fromDisplay(1) // user typed "1" in ft mode
    expect(canonical).toBeCloseTo(0.3048, 9)
    expect(ft.convert(canonical)).toBeCloseTo(1, 9)
  })

  it('preserves sign for negative values (height diff)', () => {
    const m = makeStaticDistanceFormatter('m').m
    const ft = makeStaticDistanceFormatter('ft').m
    expect(m.display(-1.5)).toBe('-1.50 m')
    expect(ft.fromDisplay(-1)).toBeCloseTo(-0.3048, 9)
    expect(ft.convert(ft.fromDisplay(-1))).toBeCloseTo(-1, 9)
  })

  it('convertRounded returns a rounded number (not a string)', () => {
    // ft mode: 1 m → 3.2808…ft, default 2dp → 3.28
    const ft = makeStaticDistanceFormatter('ft').m
    expect(ft.convertRounded(1)).toBe(3.28)
    // metric mode: 1.23456 m, default 2dp → 1.23
    const m = makeStaticDistanceFormatter('m').m
    expect(m.convertRounded(1.23456)).toBe(1.23)
    // explicit decimal override
    expect(ft.convertRounded(1, 0)).toBe(3)
  })
})
