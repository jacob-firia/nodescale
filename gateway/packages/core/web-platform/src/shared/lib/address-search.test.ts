// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from 'vitest'

import { matchesAddressSearch } from './address-search'

/**
 * Mirrors `tests/unit/core/shared/search/test_address_match.py` case-for-case.
 * The two implementations must agree, so the tables must too.
 */

const MAC = 'AA:BB:CC:DD:EE:01'
const NAME = 'Row 12 North'
const NODE_ID = 'node-AA:BB:CC:DD:EE:01'

describe('matchesAddressSearch', () => {
  it.each([
    ['exact', 'AA:BB:CC:DD:EE:01'],
    ['lowercase', 'aa:bb:cc:dd:ee:01'],
    ['bare', 'AABBCCDDEE01'],
    ['bare-lowercase', 'aabbccddee01'],
    ['dashes', 'AA-BB-CC-DD-EE-01'],
    ['dots', 'AA.BB.CC.DD.EE.01'],
    ['spaces', 'AA BB CC DD EE 01'],
    ['bare-suffix', 'DDEE01'],
    ['punctuated-suffix', 'DD:EE:01'],
  ])('finds the device by its address written %s', (_label, needle) => {
    expect(matchesAddressSearch(needle, NAME, NODE_ID, MAC)).toBe(true)
  })

  it.each([
    ['separators', ':::'],
    ['mixed-separators', ' - . '],
  ])('treats an all-punctuation needle (%s) as no match', (_label, needle) => {
    expect(matchesAddressSearch(needle, NAME, NODE_ID, MAC)).toBe(false)
  })

  it('still matches a lone separator raw', () => {
    // The all-punctuation guard covers the stripped pass only; a single ':'
    // is literally present in a punctuated address.
    expect(matchesAddressSearch(':', MAC)).toBe(true)
    expect(matchesAddressSearch(':', NAME)).toBe(false)
  })

  it('leaves plain name search unchanged', () => {
    expect(matchesAddressSearch('north', NAME, NODE_ID, MAC)).toBe(true)
    expect(matchesAddressSearch('Row 12', NAME, NODE_ID, MAC)).toBe(true)
  })

  it('does not match an unrelated needle', () => {
    expect(matchesAddressSearch('FF:FF:FF', NAME, NODE_ID, MAC)).toBe(false)
    expect(matchesAddressSearch('south', NAME, NODE_ID, MAC)).toBe(false)
  })

  it('skips null and empty haystacks', () => {
    expect(matchesAddressSearch('aa', null, '')).toBe(false)
    expect(matchesAddressSearch('aa', undefined, '', MAC)).toBe(true)
  })

  it('trims the needle before matching', () => {
    // Debounced text filters hand through whatever was typed.
    expect(matchesAddressSearch('  DDEE01  ', MAC)).toBe(true)
  })
})
