// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import { truncateMiddle } from './truncate-middle'

describe('truncateMiddle', () => {
  it('returns short strings unchanged', () => {
    expect(truncateMiddle('N-6', 24)).toBe('N-6')
    expect(truncateMiddle('', 24)).toBe('')
  })

  it('returns exact-max strings unchanged', () => {
    const exact = 'A'.repeat(24)
    expect(truncateMiddle(exact, 24)).toBe(exact)
  })

  it('preserves the discriminating tail', () => {
    const name = 'WP-NORTHFIELD-SUBSTATION-B12-R04'
    expect(truncateMiddle(name, 16)).toBe('WP-NORTH…B12-R04')
    expect(truncateMiddle(name, 16).endsWith('B12-R04')).toBe(true)
  })

  it('produces results of exactly max length', () => {
    const name = 'X'.repeat(100)
    expect(truncateMiddle(name, 24)).toHaveLength(24)
    expect(truncateMiddle(name, 18, 5)).toHaveLength(18)
  })

  it('uses a single ellipsis character, not three dots', () => {
    const out = truncateMiddle('A'.repeat(50), 20)
    expect(out).toContain('…')
    expect(out).not.toContain('...')
  })

  it('falls back to tail-only when max cannot fit head + tail', () => {
    // max <= tail + 1 → ellipsis + last (max - 1) chars
    expect(truncateMiddle('ABCDEFGHIJ', 5)).toBe('…GHIJ')
    expect(truncateMiddle('ABCDEFGHIJ', 8, 7)).toBe('…DEFGHIJ')
  })

  it('degrades to a hard slice when max is below 2', () => {
    expect(truncateMiddle('ABCDEF', 1)).toBe('A')
    expect(truncateMiddle('ABCDEF', 0)).toBe('')
  })

  it('honours a custom tail length', () => {
    const name = 'NORTH-FIELD-BLOCK-12-ROW-04'
    expect(truncateMiddle(name, 14, 6).endsWith('ROW-04')).toBe(true)
  })
})
