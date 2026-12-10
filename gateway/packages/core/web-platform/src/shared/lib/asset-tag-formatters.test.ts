// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'

import { formatMac, formatRssiDbm } from './asset-tag-formatters'

describe('formatMac', () => {
  it('formats colon-less hex string', () => {
    expect(formatMac('0011223344FF')).toBe('00:11:22:33:44:FF')
  })

  it('handles existing colons and lowercase input', () => {
    expect(formatMac('00:11:22:33:44:ff')).toBe('00:11:22:33:44:FF')
  })

  it('left-pads short input', () => {
    expect(formatMac('1234')).toBe('00:00:00:00:12:34')
  })
})

describe('formatRssiDbm', () => {
  it('formats negative RSSI with Unicode minus', () => {
    expect(formatRssiDbm(-42)).toBe('−42 dBm')
  })

  it('rounds to nearest integer', () => {
    expect(formatRssiDbm(-42.7)).toBe('−43 dBm')
  })

  it('handles non-negative values', () => {
    expect(formatRssiDbm(0)).toBe('0 dBm')
  })
})
