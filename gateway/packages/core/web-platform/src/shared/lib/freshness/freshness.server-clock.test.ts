// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Counting down on the gateway's clock rather than the browser's.
 *
 * Subtracting a gateway timestamp from `Date.now()` quietly measures the gap
 * between two machines rather than the time until the next poll. Two operators
 * whose laptops disagree would see two different numbers for one device, and
 * neither would match what the gateway was actually about to do.
 *
 * So the payload carries the server's own `now` beside the anchor, and the
 * helpers measure the offset between them, so the browser clock only supplies the
 * *tick* and never the *answer*.
 */
import { describe, expect, it } from 'vitest'
import {
  secondsUntilOnServerClock,
  serverClockSkewMs,
} from './freshness.rules'

const SERVER_NOW = 1_700_000_000_000

describe('serverClockSkewMs', () => {
  it('is zero when the clocks agree', () => {
    expect(serverClockSkewMs(SERVER_NOW, SERVER_NOW)).toBe(0)
  })

  it('is positive when the browser runs ahead', () => {
    expect(serverClockSkewMs(SERVER_NOW, SERVER_NOW + 90_000)).toBe(90_000)
  })

  it('is negative when the browser runs behind', () => {
    expect(serverClockSkewMs(SERVER_NOW, SERVER_NOW - 5_000)).toBe(-5_000)
  })
})

describe('secondsUntilOnServerClock', () => {
  it('counts down to the anchor when the clocks agree', () => {
    const skew = serverClockSkewMs(SERVER_NOW, SERVER_NOW)
    expect(
      secondsUntilOnServerClock(SERVER_NOW + 20_000, skew, SERVER_NOW)
    ).toBe(20)
  })

  it('gives the same answer on a browser clock that is minutes off', () => {
    // The whole point: an operator whose laptop is 5 minutes fast must not see
    // a countdown 5 minutes out of step with the gateway's poll loop.
    const clientNow = SERVER_NOW + 300_000
    const skew = serverClockSkewMs(SERVER_NOW, clientNow)
    expect(secondsUntilOnServerClock(SERVER_NOW + 20_000, skew, clientNow)).toBe(
      20
    )
  })

  it('ticks down as the local clock advances between responses', () => {
    const skew = serverClockSkewMs(SERVER_NOW, SERVER_NOW)
    const target = SERVER_NOW + 20_000
    expect(secondsUntilOnServerClock(target, skew, SERVER_NOW + 1_000)).toBe(19)
    expect(secondsUntilOnServerClock(target, skew, SERVER_NOW + 15_000)).toBe(5)
  })

  it('counts negative once the estimate has been overshot', () => {
    // The target is an estimate from recent cycle timings, so passing it is a
    // real event. Flooring at zero would collapse "due about now" and "three
    // seconds late" into one reading, and the second is the one worth seeing.
    const skew = serverClockSkewMs(SERVER_NOW, SERVER_NOW)
    expect(
      secondsUntilOnServerClock(SERVER_NOW - 3_000, skew, SERVER_NOW)
    ).toBe(-3)
  })

  it('crosses zero exactly once', () => {
    // Rounded away from zero below it, so a ticking display reads 1, 0, -1
    // instead of resting on 0 through two consecutive seconds.
    const skew = serverClockSkewMs(SERVER_NOW, SERVER_NOW)
    expect(secondsUntilOnServerClock(SERVER_NOW + 400, skew, SERVER_NOW)).toBe(1)
    expect(secondsUntilOnServerClock(SERVER_NOW, skew, SERVER_NOW)).toBe(0)
    expect(secondsUntilOnServerClock(SERVER_NOW - 400, skew, SERVER_NOW)).toBe(-1)
  })

  it('returns null when there is no anchor to count down to', () => {
    expect(secondsUntilOnServerClock(null, 0, SERVER_NOW)).toBeNull()
  })

  it('does not roll a passed anchor forward — the server re-anchors it', () => {
    // The anchor is refreshed every second, so rolling a passed anchor
    // forward would bring back the clock drift — and would also hide
    // the overrun, which on a badly lagging mesh is the whole signal.
    const skew = serverClockSkewMs(SERVER_NOW, SERVER_NOW)
    expect(
      secondsUntilOnServerClock(SERVER_NOW - 60_000, skew, SERVER_NOW)
    ).toBe(-60)
  })
})
