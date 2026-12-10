// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'

import {
  hoursAgoLabels,
  timeAxis,
  timeTickLabels,
  trendHeadline,
  valueScale,
} from './trend-scale'

const MINUTE = 60_000

describe('valueScale', () => {
  it('holds the readings in round steps', () => {
    expect(valueScale(4.5, 12.4, 1)).toEqual({
      lo: 0,
      hi: 15,
      ticks: [0, 5, 10, 15],
    })
  })

  it('widens a narrow band to three intervals, below first', () => {
    expect(valueScale(61, 63, 5)).toEqual({
      lo: 55,
      hi: 70,
      ticks: [55, 60, 65, 70],
    })
  })

  it('draws a flat line inside a band rather than on an edge', () => {
    const { lo, hi } = valueScale(20, 20, 1)
    expect(lo).toBeLessThan(20)
    expect(hi).toBeGreaterThan(20)
  })
})

describe('timeAxis', () => {
  it('opens on the tick before the oldest reading and steps to fit six', () => {
    const t0 = Date.UTC(2026, 10, 16, 16, 24, 36)
    const axis = timeAxis(t0, t0 + 590_000)
    expect(axis.start).toBe(Date.UTC(2026, 10, 16, 16, 24))
    expect(axis.ticks).toHaveLength(6)
    expect(axis.ticks[1]! - axis.ticks[0]!).toBe(2 * MINUTE)
    expect(axis.end).toBe(t0 + 590_000)
  })

  it('counts the opening tick before the oldest reading against the cap', () => {
    // 5:53:50 to 6:04:00 is ten minutes, but opening on 5:52 takes seven
    // two-minute ticks, one more than a cap of six.
    const oldest = Date.UTC(2026, 10, 20, 17, 53, 50)
    const newest = Date.UTC(2026, 10, 20, 18, 4, 0)
    const six = timeAxis(oldest, newest, 6)
    expect(six.ticks.length).toBeLessThanOrEqual(6)
    expect(six.ticks[1]! - six.ticks[0]!).toBe(5 * MINUTE)
    const seven = timeAxis(oldest, newest, 7)
    expect(seven.ticks).toHaveLength(7)
    expect(seven.start).toBe(Date.UTC(2026, 10, 20, 17, 52))
    expect(seven.ticks[1]! - seven.ticks[0]!).toBe(2 * MINUTE)
  })

  it("keeps a phone's three labels when the window opens after a round time", () => {
    const oldest = Date.UTC(2026, 10, 20, 17, 54, 50)
    const newest = Date.UTC(2026, 10, 20, 18, 5, 0)
    const axis = timeAxis(oldest, newest, 3)
    expect(axis.ticks.length).toBeLessThanOrEqual(3)
    expect(axis.start).toBeLessThanOrEqual(oldest)
  })
})

describe('timeTickLabels', () => {
  it('gives AM or PM once, on the last tick', () => {
    const labels = ['10:24 AM', '10:26 AM', '10:28 AM']
    expect(timeTickLabels([1, 2, 3], t => labels[t - 1]!)).toEqual([
      '10:24',
      '10:26',
      '10:28 AM',
    ])
  })
})

describe('hoursAgoLabels', () => {
  it('counts hours back from the newest, which is now', () => {
    expect(hoursAgoLabels([-2 * 3_600_000, -3_600_000, 0], 0)).toEqual([
      '2 h ago',
      '1 h ago',
      'Now',
    ])
  })
})

describe('trendHeadline', () => {
  const temperature = { currentLabel: '12.2 °C', high: 8, low: -5, unit: '°C' }

  it('names a threshold the scale leaves out, and where', () => {
    expect(trendHeadline(temperature, { lo: 0, hi: 15 }, 1)).toBe(
      'Now 12.2 °C · low alarm -5.0 °C is below this scale'
    )
  })

  it('names both when both are out', () => {
    expect(
      trendHeadline(
        { currentLabel: '62 %RH', high: 95, low: 20, unit: '%RH' },
        { lo: 55, hi: 70 },
        0
      )
    ).toBe('Now 62 %RH · alarms at 20 and 95 %RH are outside this scale')
  })

  it('says only the reading when every threshold is drawn', () => {
    expect(trendHeadline(temperature, { lo: -10, hi: 15 }, 1)).toBe(
      'Now 12.2 °C'
    )
  })
})
