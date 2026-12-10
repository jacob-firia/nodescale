// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from 'vitest'
import { resolveFleetPollLines } from './fleet-poll-panel.rules'
import type { MeshPollSchedule } from '../../api/generated/types.gen'

const NOW = 1_780_000_000_000

/** Minimal stand-in for the Timestamp wrapper the generated client produces. */
function ts(epochMs: number) {
  return {
    valueOf: () => epochMs,
  } as unknown as MeshPollSchedule['nextCycleAt']
}

function live(overrides: Partial<MeshPollSchedule> = {}): MeshPollSchedule {
  return {
    mesh: 'subghz',
    protocol: 'wisun',
    cycleStartedAt: ts(NOW - 10_000),
    nextCycleAt: ts(NOW + 13_000),
    pollReplies: 38,
    pollTargets: 102,
    completedReplies: 99,
    completedTargets: 102,
    measuredPeriodSec: 50,
    sweepInProgress: true,
    ...overrides,
  } as MeshPollSchedule
}

function resolve(overrides: Partial<MeshPollSchedule> = {}, now = NOW) {
  return resolveFleetPollLines({ live: live(overrides), skewMs: 0, now })
}

describe('resolveFleetPollLines — the two lines', () => {
  it('reads the reply count and the countdown', () => {
    const result = resolve()

    expect(result.repliesLabel).toBe('38/102 (37%)')
    expect(result.nextCycleLabel).toBe('13s')
  })

  it('reports an empty cycle before anything has answered', () => {
    expect(resolve({ pollReplies: 0 }).repliesLabel).toBe('0/102 (0%)')
  })

  it('reports a complete cycle', () => {
    expect(resolve({ pollReplies: 102 }).repliesLabel).toBe('102/102 (100%)')
  })

  it('does not round a near-miss up to 100%', () => {
    // 101/102 is 99.02%. Rounded it prints as "100%" beside a count that
    // plainly is not all of them — which reads as a bug at exactly the moment
    // an operator is checking whether one device is missing.
    expect(resolve({ pollReplies: 101 }).repliesLabel).toBe('101/102 (99%)')
  })
})

describe('resolveFleetPollLines — what it refuses to claim', () => {
  it('says nothing at all before the first read lands', () => {
    const result = resolveFleetPollLines({
      live: undefined,
      skewMs: 0,
      now: NOW,
    })

    expect(result.repliesLabel).toBeNull()
    expect(result.nextCycleLabel).toBeNull()
    expect(result.sweepInProgress).toBe(false)
    expect(result.color).toBe('gray')
  })

  it('shows no count when nothing was asked', () => {
    // Every node offline and not yet due for retry, or the whole fleet inside
    // an expected-reboot window. "0/0 (0%)" would dress an idle loop up as a
    // total failure to answer — and would divide by zero to do it.
    const result = resolve({
      pollReplies: 0,
      pollTargets: 0,
      completedReplies: 0,
      completedTargets: 0,
    })

    expect(result.repliesLabel).toBeNull()
    expect(result.color).toBe('gray')
  })

  it('shows the count without a countdown when the period is unknown', () => {
    const result = resolve({ nextCycleAt: null, measuredPeriodSec: null })

    expect(result.repliesLabel).toBe('38/102 (37%)')
    expect(result.nextCycleLabel).toBeNull()
  })
})

describe('resolveFleetPollLines — the countdown', () => {
  it('ticks down in whole seconds', () => {
    expect(resolve({}, NOW + 10_000).nextCycleLabel).toBe('3s')
  })

  it('crosses zero once rather than resting on it', () => {
    // Rounding away from zero, as the device countdown does: a value just
    // under a second still reads as 1s, so 1 and 0 each get one second.
    expect(resolve({}, NOW + 12_500).nextCycleLabel).toBe('1s')
    expect(resolve({}, NOW + 13_000).nextCycleLabel).toBe('0s')
  })

  it('counts past zero when the cycle overruns the prediction', () => {
    // The estimate comes from the last three cycles, so overshooting it is a
    // real event: this sweep is running long. Stopping at zero would read the
    // same one second over as it does thirty, and the reply count cannot tell
    // those apart either — it only says a round is still filling.
    expect(resolve({}, NOW + 20_000).nextCycleLabel).toBe('-7s')
  })

  it('keeps counting down as the overrun grows', () => {
    // A number frozen at 0s is indistinguishable from a stalled panel. One
    // that keeps moving is how an operator sees the sweep is still running.
    expect(resolve({}, NOW + 30_000).nextCycleLabel).toBe('-17s')
  })

  it('measures against the gateway clock, not the browser one', () => {
    // A laptop two seconds fast must not show a different countdown from one
    // that is correct.
    const skewed = resolveFleetPollLines({
      live: live(),
      skewMs: 2_000,
      now: NOW + 2_000,
    })

    expect(skewed.nextCycleLabel).toBe('13s')
  })
})

describe('resolveFleetPollLines — colour bands', () => {
  it.each([
    [100, 100, 'green'],
    [95, 100, 'green'],
    [91, 100, 'green'],
    [75, 100, 'yellow'],
    [61, 100, 'yellow'],
    [50, 100, 'red'],
    [0, 100, 'red'],
  ])('%i of %i replies reads %s', (replies, targets, expected) => {
    expect(
      resolve({ completedReplies: replies, completedTargets: targets }).color
    ).toBe(expected)
  })

  it('passes the sweep flag through untouched', () => {
    // An operator hovering four seconds into a sweep reads "4/100 (4%)"
    // beside a green dot. The flag is what lets the panel mark that count as
    // in flight rather than presenting it as a verdict that contradicts the
    // colour, with no separate 'Last cycle' row. It comes
    // straight from the payload: a cycle that ended at 4/100 and a sweep
    // sitting at 4/100 are identical on every other field.
    expect(resolve({ sweepInProgress: true }).sweepInProgress).toBe(true)
    expect(resolve({ sweepInProgress: false }).sweepInProgress).toBe(false)
  })

  it('a sweep in flight does not drag the colour down', () => {
    // The case this separation exists for. On a large mesh the loop can sleep 20 s
    // then walk 100 nodes in about 30 s, so a colour taken from the filling
    // count would read red for roughly the first 18 s of every 50 — about a
    // third of all time, on a fleet where every node is answering.
    const midSweep = resolve({
      pollReplies: 4,
      pollTargets: 100,
      completedReplies: 99,
      completedTargets: 100,
    })

    expect(midSweep.repliesLabel).toBe('4/100 (4%)')
    expect(midSweep.color).toBe('green')
  })

  it('still goes red when the finished cycle was genuinely bad', () => {
    // The separation must not make the indicator unable to report trouble.
    const bad = resolve({
      pollReplies: 2,
      pollTargets: 100,
      completedReplies: 40,
      completedTargets: 100,
    })

    expect(bad.color).toBe('red')
  })

  it('treats the boundaries as exclusive', () => {
    // Green above 90% responding, yellow above 60%: tested *at* 90 and 60
    // rather than near them, since that is where an off-by-one would show.
    expect(resolve({ completedReplies: 90, completedTargets: 100 }).color).toBe(
      'yellow'
    )
    expect(resolve({ completedReplies: 60, completedTargets: 100 }).color).toBe(
      'red'
    )
  })
})

describe('resolveFleetPollLines — the staleness guard', () => {
  it('refuses to extrapolate when the read has stalled', () => {
    // A popover whose refetches have stopped would otherwise tick on to -120s
    // while the gateway's true countdown never passes -6s. Two minutes of
    // silence must read as "old data", not as a two-minute overrun.
    const stale = resolveFleetPollLines({
      live: live(),
      skewMs: 0,
      now: NOW + 120_000,
      dataUpdatedAt: NOW,
    })

    expect(stale.nextCycleLabel).toBe('—')
    expect(stale.staleAgeLabel).toBe('Data from 120s ago')
  })

  it('keeps an honest overrun inside the threshold', () => {
    // A genuinely long sweep with a live read behind it still counts negative
    // — the guard must not swallow the signal the unclamped countdown exists
    // to carry.
    const overrun = resolveFleetPollLines({
      live: live(),
      skewMs: 0,
      now: NOW + 20_000,
      dataUpdatedAt: NOW + 12_000,
    })

    expect(overrun.nextCycleLabel).toBe('-7s')
    expect(overrun.staleAgeLabel).toBeNull()
  })

  it('treats ten seconds of age as the edge of fresh', () => {
    const edge = resolveFleetPollLines({
      live: live(),
      skewMs: 0,
      now: NOW + 10_000,
      dataUpdatedAt: NOW,
    })

    expect(edge.nextCycleLabel).toBe('3s')
    expect(edge.staleAgeLabel).toBeNull()
  })

  it('keeps the finished-cycle facts while dashing the prediction', () => {
    // Only the countdown extrapolates, so only the countdown lies when the
    // anchor freezes. The counts and the colour are stamped facts — old, and
    // the caption says how old, but not fiction.
    const stale = resolveFleetPollLines({
      live: live(),
      skewMs: 0,
      now: NOW + 60_000,
      dataUpdatedAt: NOW,
    })

    expect(stale.repliesLabel).toBe('38/102 (37%)')
    expect(stale.color).toBe('green')
  })

  it('claims no staleness before the first read', () => {
    const none = resolveFleetPollLines({
      live: undefined,
      skewMs: 0,
      now: NOW,
      dataUpdatedAt: 0,
    })

    expect(none.staleAgeLabel).toBeNull()
  })
})

describe('resolveFleetPollLines — the visibility grace', () => {
  it('holds the caption while the page just became visible', () => {
    // Chrome pauses a hidden or occluded page's refetches by design, so on
    // every tab-return the data is legitimately old for the ~1s until the
    // catch-up read lands. Alarming there would turn routine window-switching
    // into constant caption noise. The number is still not current, so it is
    // dashed, but the alarm waits out the catch-up.
    const graced = resolveFleetPollLines({
      live: live(),
      skewMs: 0,
      now: NOW + 120_000,
      dataUpdatedAt: NOW,
      visibleSince: NOW + 115_000,
    })

    expect(graced.nextCycleLabel).toBe('—')
    expect(graced.staleAgeLabel).toBeNull()
  })

  it('reports the true data age once the grace expires', () => {
    // Visible for 15s with no read landing is the real disease. The age in
    // the caption is the DATA's age, not the visibility clock's — the reader
    // is told how old the numbers are, not how long the tab has been open.
    const expired = resolveFleetPollLines({
      live: live(),
      skewMs: 0,
      now: NOW + 120_000,
      dataUpdatedAt: NOW,
      visibleSince: NOW + 105_000,
    })

    expect(expired.nextCycleLabel).toBe('—')
    expect(expired.staleAgeLabel).toBe('Data from 120s ago')
  })
})
