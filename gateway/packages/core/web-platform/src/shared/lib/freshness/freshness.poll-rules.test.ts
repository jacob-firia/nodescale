// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Missed-poll freshness rules.
 *
 * The rule these replace coloured on a 30 s wall clock, which was calibrated to
 * a 5 s development cadence. On a field gateway polling every ~60 s it was amber
 * permanently and meant nothing — "a yellow dot for 'everything is a minute old'
 * is wrong when the poll loop IS a minute".
 */
import { describe, expect, it } from 'vitest'
import {
  computeContactColor,
  computeFleetPollColor,
  computeFleetShareColor,
  formatMissedPolls,
  formatNextPoll,
} from './freshness.rules'
import type { PollSchedule } from './freshness.types'

const OBSERVED = 1_700_000_000_000

function schedule(overrides: Partial<PollSchedule> = {}): PollSchedule {
  return {
    failedPolls: 0,
    maxFailedPolls: 3,
    nextPollAt: null,
    pollIntervalSec: 5,
    ...overrides,
  }
}

describe('computeContactColor', () => {
  it('is green while no poll has been missed', () => {
    expect(computeContactColor(true, OBSERVED, schedule(), 0, 30_000)).toBe(
      'green'
    )
  })

  it('stays green at a wall-clock age equal to the poll interval', () => {
    // 60 s old on a 60 s poll loop is exactly on time, not drifting.
    const poll = schedule({ pollIntervalSec: 60 })
    expect(computeContactColor(true, OBSERVED, poll, 60_000, 30_000)).toBe(
      'green'
    )
  })

  it('goes amber on the first missed poll', () => {
    const poll = schedule({ failedPolls: 1 })
    expect(computeContactColor(true, OBSERVED, poll, 0, 30_000)).toBe('yellow')
  })

  it('stays amber at the miss budget while the gateway still calls it online', () => {
    // Red for one poll and then grey would flash a colour the device never
    // earns: a device missing polls is amber, and an offline one is grey.
    const poll = schedule({ failedPolls: 3 })
    expect(computeContactColor(true, OBSERVED, poll, 0, 30_000)).toBe('yellow')
  })

  it('greys a device the gateway calls offline, whatever the miss count', () => {
    for (const failedPolls of [0, 3, 9]) {
      const poll = schedule({ failedPolls })
      expect(computeContactColor(false, OBSERVED, poll, 0, 30_000)).toBe('gray')
    }
  })

  it('reports absence as gray, not as freshness', () => {
    expect(computeContactColor(null, null, schedule(), null, 30_000)).toBe(
      'gray'
    )
  })

  it('falls back to the wall clock when the payload carries no schedule', () => {
    expect(computeContactColor(true, OBSERVED, null, 45_000, 30_000)).toBe(
      'yellow'
    )
    expect(computeContactColor(true, OBSERVED, null, 5_000, 30_000)).toBe(
      'green'
    )
  })
})

describe('formatNextPoll', () => {
  it('always reports seconds, never minutes', () => {
    // The requirement is explicit: "Never convert countdown to minutes, always show
    // seconds." A poll loop measured in minutes still counts down in seconds.
    expect(formatNextPoll(59)).toBe('Next poll: 59s')
    expect(formatNextPoll(60)).toBe('Next poll: 60s')
    expect(formatNextPoll(119)).toBe('Next poll: 119s')
    expect(formatNextPoll(3600)).toBe('Next poll: 3600s')
  })

  it('renders nothing when there is no next poll', () => {
    expect(formatNextPoll(null)).toBeNull()
  })
})

describe('formatMissedPolls', () => {
  it('says nothing while every poll is landing', () => {
    expect(formatMissedPolls(schedule())).toBeNull()
  })

  it('names the miss budget while it is being spent', () => {
    expect(formatMissedPolls(schedule({ failedPolls: 2 }))).toBe('Dropped: 2/3')
  })

  it('says OFFLINE rather than making the reader do the arithmetic', () => {
    expect(formatMissedPolls(schedule({ failedPolls: 3 }))).toBe('OFFLINE')
  })

  it('says nothing when no schedule is known', () => {
    expect(formatMissedPolls(null)).toBeNull()
    expect(formatMissedPolls(schedule({ maxFailedPolls: 0 }))).toBeNull()
  })
})

describe('computeFleetShareColor', () => {
  it('is green only strictly above 90%', () => {
    expect(computeFleetShareColor(1)).toBe('green')
    expect(computeFleetShareColor(0.91)).toBe('green')
    expect(computeFleetShareColor(0.9)).toBe('yellow')
  })

  it('is yellow only strictly above 60%', () => {
    expect(computeFleetShareColor(0.61)).toBe('yellow')
    expect(computeFleetShareColor(0.6)).toBe('red')
    expect(computeFleetShareColor(0)).toBe('red')
  })
})

describe('computeFleetPollColor', () => {
  it('grades the share that replied with the fleet-share rule', () => {
    expect(computeFleetPollColor(183, 185)).toBe('green')
    expect(computeFleetPollColor(6, 7)).toBe('yellow')
    expect(computeFleetPollColor(3, 5)).toBe('red')
  })

  it('is gray when nobody was asked, not red', () => {
    expect(computeFleetPollColor(0, 0)).toBe('gray')
  })
})
