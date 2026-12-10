// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect, beforeEach } from 'vitest'
import { Timestamp, setCurrentTimezone, getCurrentTimezone } from './timestamp'

describe('Timestamp', () => {
  beforeEach(() => {
    setCurrentTimezone('UTC')
  })

  it('constructs from an ISO string', () => {
    const ts = new Timestamp('2026-04-24T14:30:00Z')
    expect(ts.valueOf()).toBe(1777041000000)
  })

  it('constructs from a Date', () => {
    const ts = new Timestamp(new Date('2026-04-24T14:30:00Z'))
    expect(ts.valueOf()).toBe(1777041000000)
  })

  it('constructs from a number (epoch ms)', () => {
    const ts = new Timestamp(1777041000000)
    expect(ts.valueOf()).toBe(1777041000000)
  })

  it('throws on an invalid ISO string', () => {
    expect(() => new Timestamp('not-a-date')).toThrow(/invalid timestamp/i)
  })

  it('toString() formats using current timezone', () => {
    setCurrentTimezone('UTC')
    const ts = new Timestamp('2026-04-24T14:30:00Z')
    expect(ts.toString()).toMatch(/Apr 24, 2026.*2:30:00 PM/)
  })

  it('toString() updates when timezone changes', () => {
    const ts = new Timestamp('2026-04-24T14:30:00Z')
    setCurrentTimezone('UTC')
    const utc = ts.toString()
    setCurrentTimezone('America/Los_Angeles')
    const la = ts.toString()
    expect(utc).not.toBe(la)
  })

  it('toJSON() returns UTC ISO 8601', () => {
    const ts = new Timestamp('2026-04-24T14:30:00.123Z')
    expect(ts.toJSON()).toBe('2026-04-24T14:30:00.123Z')
  })

  it('valueOf() enables numeric comparison', () => {
    const early = new Timestamp('2026-04-24T10:00:00Z')
    const late = new Timestamp('2026-04-24T14:00:00Z')
    expect(early < late).toBe(true)
    expect(late.valueOf() - early.valueOf()).toBe(4 * 60 * 60 * 1000)
  })

  it('format("time") produces time-only string', () => {
    const ts = new Timestamp('2026-04-24T14:30:00Z')
    expect(ts.format('time')).toMatch(/2:30 PM/)
  })

  it('format("date") produces date-only string', () => {
    const ts = new Timestamp('2026-04-24T14:30:00Z')
    expect(ts.format('date')).toMatch(/Apr 24, 2026/)
  })

  it('format("log") produces high-precision log string', () => {
    const ts = new Timestamp('2026-04-24T14:30:45.123Z')
    expect(ts.format('log')).toMatch(/14:30:45\.123/)
  })

  it('relative() returns "just now" for fresh timestamps', () => {
    const now = Date.now()
    const ts = new Timestamp(now)
    expect(ts.relative(now)).toBe('just now')
  })

  it('relative() returns minutes for recent past', () => {
    const now = Date.now()
    const ts = new Timestamp(now - 5 * 60_000)
    expect(ts.relative(now)).toBe('5m ago')
  })

  it('relative() falls back to absolute format past the 7d threshold', () => {
    // 48h now renders "2d ago" (days bucket). Use ≥ 7d to trigger the absolute fallback.
    const now = Date.now()
    const ts = new Timestamp(now - 8 * 24 * 60 * 60 * 1000)
    expect(ts.relative(now)).toMatch(/\d{4}/)
  })

  it('getCurrentTimezone returns the set value', () => {
    setCurrentTimezone('America/New_York')
    expect(getCurrentTimezone()).toBe('America/New_York')
  })
})
