// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import { formatUptime } from './format-uptime'

describe('formatUptime', () => {
  it('returns em-dash for null/undefined', () => {
    expect(formatUptime(null)).toBe('—')
    expect(formatUptime(undefined)).toBe('—')
  })

  it('formats minutes only when under 1 hour', () => {
    expect(formatUptime(0)).toBe('0m')
    expect(formatUptime(59)).toBe('0m')
    expect(formatUptime(60)).toBe('1m')
    expect(formatUptime(2700)).toBe('45m')
    expect(formatUptime(3599)).toBe('59m')
  })

  it('formats hours, omitting zero minutes', () => {
    expect(formatUptime(3600)).toBe('1h')
    expect(formatUptime(7200)).toBe('2h')
  })

  it('formats hours and minutes when both non-zero', () => {
    expect(formatUptime(3661)).toBe('1h 1m')
    expect(formatUptime(7325)).toBe('2h 2m')
    expect(formatUptime(9000)).toBe('2h 30m')
  })

  it('formats days, omitting zero components', () => {
    expect(formatUptime(86400)).toBe('1d')
    expect(formatUptime(90000)).toBe('1d 1h')
    expect(formatUptime(90061)).toBe('1d 1h 1m')
    expect(formatUptime(180000)).toBe('2d 2h')
  })
})
