// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import { formatTimeRemaining } from './format-time-remaining'

describe('formatTimeRemaining', () => {
  it('returns empty string for null/undefined/zero/negative', () => {
    expect(formatTimeRemaining(null)).toBe('')
    expect(formatTimeRemaining(undefined)).toBe('')
    expect(formatTimeRemaining(0)).toBe('')
    expect(formatTimeRemaining(-10)).toBe('')
  })

  it('returns "<1m" for less than 60 seconds', () => {
    expect(formatTimeRemaining(1)).toBe('<1m')
    expect(formatTimeRemaining(30)).toBe('<1m')
    expect(formatTimeRemaining(59)).toBe('<1m')
  })

  it('formats minutes only when under 1 hour', () => {
    expect(formatTimeRemaining(60)).toBe('1m')
    expect(formatTimeRemaining(300)).toBe('5m')
    expect(formatTimeRemaining(3540)).toBe('59m')
  })

  it('formats hours and minutes', () => {
    expect(formatTimeRemaining(3600)).toBe('1h')
    expect(formatTimeRemaining(3660)).toBe('1h 1m')
    expect(formatTimeRemaining(7500)).toBe('2h 5m')
  })

  it('drops minutes when exactly on the hour', () => {
    expect(formatTimeRemaining(7200)).toBe('2h')
  })
})
