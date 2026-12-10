// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from 'vitest'
import { formatDuration, formatDurationLong } from './duration-utils'

describe('formatDuration', () => {
  it('returns null for null input', () => {
    expect(formatDuration(null)).toBe(null)
  })

  it('formats seconds under 1 minute as "< 1m"', () => {
    expect(formatDuration(0)).toBe('< 1m')
    expect(formatDuration(30)).toBe('< 1m')
    expect(formatDuration(59)).toBe('< 1m')
  })

  it('formats minutes without hours', () => {
    expect(formatDuration(60)).toBe('1m')
    expect(formatDuration(120)).toBe('2m')
    expect(formatDuration(3540)).toBe('59m')
  })

  it('formats hours and minutes', () => {
    expect(formatDuration(3600)).toBe('1h 0m')
    expect(formatDuration(3660)).toBe('1h 1m')
    expect(formatDuration(7200)).toBe('2h 0m')
    expect(formatDuration(8100)).toBe('2h 15m')
  })

  it('formats days and hours for long durations', () => {
    expect(formatDuration(86400)).toBe('1d 0h')
    expect(formatDuration(90000)).toBe('1d 1h')
    expect(formatDuration(172800)).toBe('2d 0h')
  })

  it('returns null for negative, NaN, and Infinity', () => {
    expect(formatDuration(-1)).toBe(null)
    expect(formatDuration(NaN)).toBe(null)
    expect(formatDuration(Infinity)).toBe(null)
    expect(formatDuration(-Infinity)).toBe(null)
  })
})

describe('formatDurationLong', () => {
  it('returns null for null input', () => {
    expect(formatDurationLong(null)).toBe(null)
  })

  it('returns null for negative, NaN, and Infinity', () => {
    expect(formatDurationLong(-1)).toBe(null)
    expect(formatDurationLong(NaN)).toBe(null)
    expect(formatDurationLong(Infinity)).toBe(null)
  })

  it('formats seconds under 1 minute', () => {
    expect(formatDurationLong(0)).toBe('< 1 minute')
    expect(formatDurationLong(30)).toBe('< 1 minute')
    expect(formatDurationLong(59)).toBe('< 1 minute')
  })

  it('formats minutes with correct pluralization', () => {
    expect(formatDurationLong(60)).toBe('1 minute')
    expect(formatDurationLong(120)).toBe('2 minutes')
    expect(formatDurationLong(3540)).toBe('59 minutes')
  })

  it('formats hours and minutes', () => {
    expect(formatDurationLong(3600)).toBe('1 hour')
    expect(formatDurationLong(3661)).toBe('1 hour, 1 minute')
    expect(formatDurationLong(7200)).toBe('2 hours')
    expect(formatDurationLong(8100)).toBe('2 hours, 15 minutes')
  })

  it('formats days and hours, omitting minutes', () => {
    expect(formatDurationLong(86400)).toBe('1 day')
    expect(formatDurationLong(90061)).toBe('1 day, 1 hour')
    expect(formatDurationLong(172800)).toBe('2 days')
    expect(formatDurationLong(604800)).toBe('7 days')
  })

  it('omits zero-value segments', () => {
    expect(formatDurationLong(86400)).toBe('1 day')
    expect(formatDurationLong(7200)).toBe('2 hours')
  })
})
