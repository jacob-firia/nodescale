// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { beforeEach, describe, expect, it } from 'vitest'

import { Timestamp, setCurrentTimezone } from './timestamp'
import { formatHoldEnd } from './format-hold-end'

describe('formatHoldEnd', () => {
  beforeEach(() => {
    setCurrentTimezone('UTC')
  })

  it('reads a Timestamp as the same instant a raw ISO string gives', () => {
    // What the API actually delivers. Every datetime field arrives wrapped, so
    // this — not the string form — is the shape every caller passes in.
    const deadline = '2026-09-04T20:15:00Z'
    const fromString = formatHoldEnd({
      holdUntil: deadline,
      remainingSeconds: 12 * 60,
    })
    const fromTimestamp = formatHoldEnd({
      holdUntil: new Timestamp(deadline),
      remainingSeconds: 12 * 60,
    })

    expect(fromTimestamp).toBe(fromString)
    expect(fromTimestamp).toBe('until 8:15 PM · 12m left')
  })

  it('names the clock time and the time left when both are known', () => {
    const label = formatHoldEnd({
      holdUntil: '2026-09-04T20:15:00Z',
      remainingSeconds: 12 * 60,
    })

    expect(label).toMatch(/^until \d{1,2}:\d{2} [AP]M · 12m left$/)
  })

  it('gives only the time left when the device reports no deadline', () => {
    expect(formatHoldEnd({ holdUntil: null, remainingSeconds: 1500 })).toBe(
      '25m left'
    )
  })

  it('says nothing when no hold is running', () => {
    expect(formatHoldEnd({ holdUntil: null, remainingSeconds: 0 })).toBe('')
    expect(formatHoldEnd({ holdUntil: null, remainingSeconds: null })).toBe('')
    expect(
      formatHoldEnd({ holdUntil: '2026-09-04T20:15:00Z', remainingSeconds: 0 })
    ).toBe('')
  })

  it('rounds the time left the way the rest of the app does', () => {
    expect(formatHoldEnd({ holdUntil: null, remainingSeconds: 30 })).toBe(
      '<1m left'
    )
    expect(formatHoldEnd({ holdUntil: null, remainingSeconds: 4500 })).toBe(
      '1h 15m left'
    )
  })
})
