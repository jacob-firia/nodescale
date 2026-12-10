// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The three things the mesh-contact panel can be saying.
 *
 * Counting down, waiting on a verdict, or reporting misses. Without the middle
 * one the miss line would seem to arrive out of nowhere: the countdown would
 * already have reset and be ticking through a cadence the gateway has not
 * started, because it is still waiting to hear whether the last poll came back.
 */
import { describe, expect, it } from 'vitest'
import { Timestamp } from '../../lib/timestamp'
import { resolveMeshContactLines } from './mesh-contact-panel.rules'
import type { FreshnessEntry } from '../../lib/freshness'
import type { NodePollSchedule } from '../../api/generated/types.gen'

const SERVER_NOW = 1_700_000_000_000

function entry(overrides: Partial<FreshnessEntry> = {}): FreshnessEntry {
  return {
    key: 'device-contact',
    label: 'Last contact',
    nodeId: 'node-001',
    observedAt: new Timestamp(SERVER_NOW - 5_000),
    online: true,
    staleAfterMs: 30_000,
    drivesDot: true,
    poll: {
      failedPolls: 0,
      maxFailedPolls: 3,
      nextPollAt: new Timestamp(SERVER_NOW + 20_000),
      pollIntervalSec: 20,
    },
    ageMs: 5_000,
    color: 'green',
    ageLabel: '5s ago',
    absoluteLabel: 'CACHED STAMP',
    ...overrides,
  }
}

function live(
  overrides: Partial<NodePollSchedule> = {}
): NodePollSchedule {
  return {
    serverNow: new Timestamp(SERVER_NOW),
    online: true,
    lastSeen: new Timestamp(SERVER_NOW - 3_000),
    nextPollAt: new Timestamp(SERVER_NOW + 17_000),
    pollIntervalSec: 20,
    failedPolls: 0,
    maxFailedPolls: 3,
    attemptInFlight: false,
    attemptDeadlineAt: null,
    ...overrides,
  }
}

describe('resolveMeshContactLines', () => {
  it('counts down from the live anchor, not the cached one', () => {
    // The cached payload says 20 s; the gateway says 17. The gateway wins —
    // that gap IS the drift this whole path exists to remove.
    const lines = resolveMeshContactLines({
      entry: entry(),
      live: live(),
      skewMs: 0,
      now: SERVER_NOW,
    })
    expect(lines.secondsToNextPoll).toBe(17)
  })

  it('prefers the live contact stamp over the cached one', () => {
    const lines = resolveMeshContactLines({
      entry: entry(),
      live: live(),
      skewMs: 0,
      now: SERVER_NOW,
    })
    expect(lines.updatedLabel).not.toBe('CACHED STAMP')
  })

  it('keeps counting through an in-flight attempt', () => {
    // The row carries seconds and nothing else: the countdown runs through an
    // in-flight attempt, and the miss line is what reports the attempt's verdict when it lands.
    const lines = resolveMeshContactLines({
      entry: entry(),
      live: live({
        attemptInFlight: true,
        attemptDeadlineAt: new Timestamp(SERVER_NOW + 10_000),
      }),
      skewMs: 0,
      now: SERVER_NOW,
    })
    expect(lines.secondsToNextPoll).toBe(17)
  })

  it('reports the miss ladder from the live read', () => {
    const lines = resolveMeshContactLines({
      entry: entry(),
      live: live({ failedPolls: 2, maxFailedPolls: 3 }),
      skewMs: 0,
      now: SERVER_NOW,
    })
    expect(lines.missedLine).toBe('Dropped: 2/3')
  })

  it('says OFFLINE rather than 3/3 at the budget', () => {
    const lines = resolveMeshContactLines({
      entry: entry(),
      live: live({ failedPolls: 3, maxFailedPolls: 3, online: false }),
      skewMs: 0,
      now: SERVER_NOW,
    })
    expect(lines.missedLine).toBe('OFFLINE')
  })

  it('keeps counting down while offline, on the retry cadence', () => {
    const lines = resolveMeshContactLines({
      entry: entry(),
      live: live({
        failedPolls: 3,
        online: false,
        pollIntervalSec: 30,
        nextPollAt: new Timestamp(SERVER_NOW + 28_000),
      }),
      skewMs: 0,
      now: SERVER_NOW,
    })
    expect(lines.secondsToNextPoll).toBe(28)
  })

  it('is unmoved by a browser clock that is minutes off', () => {
    const clientNow = SERVER_NOW + 300_000
    const lines = resolveMeshContactLines({
      entry: entry(),
      live: live(),
      skewMs: 300_000,
      now: clientNow,
    })
    expect(lines.secondsToNextPoll).toBe(17)
  })

  it('dashes the countdown until the live read lands', () => {
    const lines = resolveMeshContactLines({
      entry: entry(),
      live: undefined,
      skewMs: 0,
      now: SERVER_NOW,
    })
    // The cached anchor is from whatever payload landed last. Counting from
    // it would flash a positive number that the live read then replaces with
    // a negative one, so the row waits for the live read instead.
    expect(lines.secondsToNextPoll).toBeNull()
    expect(lines.countdownPending).toBe(true)
    expect(lines.updatedLabel).toBe('CACHED STAMP')
  })

  it('stops waiting once the live read lands', () => {
    const lines = resolveMeshContactLines({
      entry: entry(),
      live: live(),
      skewMs: 0,
      now: SERVER_NOW,
    })
    expect(lines.countdownPending).toBe(false)
    expect(lines.liveErrorLabel).toBeNull()
  })

  it('says so when the live read fails before any answer', () => {
    const lines = resolveMeshContactLines({
      entry: entry(),
      live: undefined,
      liveFailed: true,
      skewMs: 0,
      now: SERVER_NOW,
    })
    expect(lines.secondsToNextPoll).toBeNull()
    expect(lines.countdownPending).toBe(true)
    expect(lines.liveErrorLabel).toBe('Could not read the poll schedule')
  })

  it('says Unknown when nothing has ever been observed', () => {
    const lines = resolveMeshContactLines({
      entry: entry({ absoluteLabel: null, poll: null }),
      live: undefined,
      skewMs: 0,
      now: SERVER_NOW,
    })
    expect(lines.updatedLabel).toBe('Unknown')
    expect(lines.secondsToNextPoll).toBeNull()
    // No schedule to wait for: the row is left out rather than dashed.
    expect(lines.countdownPending).toBe(false)
    expect(lines.missedLine).toBeNull()
  })
})

describe('past the estimate, the number keeps counting', () => {
  it('goes negative rather than resting on zero', () => {
    // The estimate is built from what the poll loop has recently been doing,
    // so overshooting it is a real event. Stopping at zero would collapse
    // "due about now" and "nine seconds late" into one reading.
    const lines = resolveMeshContactLines({
      entry: entry(),
      live: live({ nextPollAt: new Timestamp(SERVER_NOW - 9_000) }),
      skewMs: 0,
      now: SERVER_NOW,
    })

    expect(lines.secondsToNextPoll).toBe(-9)
  })

  it('reaches zero exactly once on the way down', () => {
    // Rounding away from zero on the negative side, so the sequence is
    // 2, 1, 0, -1 rather than sitting on 0 for two different seconds.
    const at = (offsetMs: number) =>
      resolveMeshContactLines({
        entry: entry(),
        live: live({ nextPollAt: new Timestamp(SERVER_NOW + offsetMs) }),
        skewMs: 0,
        now: SERVER_NOW,
      }).secondsToNextPoll

    expect(at(400)).toBe(1)
    expect(at(0)).toBe(0)
    expect(at(-400)).toBe(-1)
  })

  it('stays negative through an in-flight attempt rather than blanking', () => {
    // An overdue node whose retry is out: the number keeps reporting how late
    // the last estimate was, instead of disappearing for the length of the
    // RPC timeout and coming back as a fresh cycle with no explanation.
    const lines = resolveMeshContactLines({
      entry: entry(),
      live: live({
        nextPollAt: new Timestamp(SERVER_NOW - 4_000),
        attemptInFlight: true,
        attemptDeadlineAt: new Timestamp(SERVER_NOW + 10_000),
      }),
      skewMs: 0,
      now: SERVER_NOW,
    })

    expect(lines.secondsToNextPoll).toBe(-4)
  })

  it('leaves a running countdown alone', () => {
    const lines = resolveMeshContactLines({
      entry: entry(),
      live: live(),
      skewMs: 0,
      now: SERVER_NOW,
    })

    expect(lines.secondsToNextPoll).toBe(17)
  })

  it('shows no number from a cached anchor that has already passed', () => {
    const lines = resolveMeshContactLines({
      entry: entry({
        poll: {
          failedPolls: 0,
          maxFailedPolls: 3,
          nextPollAt: new Timestamp(SERVER_NOW - 9_000),
          pollIntervalSec: 20,
        },
      }),
      live: undefined,
      skewMs: 0,
      now: SERVER_NOW,
    })

    expect(lines.secondsToNextPoll).toBeNull()
  })
})

describe('a property write does not disturb the countdown', () => {
  it('reports the same seconds before and after an out-of-band contact', () => {
    // What an operator sees when they set a property: the gateway dispatches
    // an expedited poll, so `lastSeen` legitimately jumps forward — but the
    // sweep it is counting to has not moved, so the number must not either.
    const sweepAt = new Timestamp(SERVER_NOW + 12_000)

    const before = resolveMeshContactLines({
      entry: entry(),
      live: live({
        nextPollAt: sweepAt,
        lastSeen: new Timestamp(SERVER_NOW - 8_000),
      }),
      skewMs: 0,
      now: SERVER_NOW,
    })

    const after = resolveMeshContactLines({
      entry: entry(),
      live: live({ nextPollAt: sweepAt, lastSeen: new Timestamp(SERVER_NOW) }),
      skewMs: 0,
      now: SERVER_NOW,
    })

    expect(after.secondsToNextPoll).toBe(before.secondsToNextPoll)
    expect(after.secondsToNextPoll).toBe(12)
    expect(after.updatedLabel).not.toBe(before.updatedLabel)
  })
})

describe('resolveMeshContactLines — the staleness guard', () => {
  it('refuses to extrapolate when the read has stalled', () => {
    const lines = resolveMeshContactLines({
      entry: entry(),
      live: live(),
      skewMs: 0,
      now: SERVER_NOW + 120_000,
      dataUpdatedAt: SERVER_NOW,
    })

    expect(lines.secondsToNextPoll).toBeNull()
    expect(lines.staleAgeLabel).toBe('Data from 120s ago')
  })

  it('stays live within the threshold', () => {
    const lines = resolveMeshContactLines({
      entry: entry(),
      live: live(),
      skewMs: 0,
      now: SERVER_NOW + 9_000,
      dataUpdatedAt: SERVER_NOW,
    })

    expect(lines.secondsToNextPoll).toBe(8)
    expect(lines.staleAgeLabel).toBeNull()
  })

  it('never marks the cached fallback stale', () => {
    // The fallback path has no live read to be stale — it is already the
    // clamped extrapolation used until one lands. The guard is about a live
    // read that stopped landing, which is a different thing.
    const lines = resolveMeshContactLines({
      entry: entry(),
      live: undefined,
      skewMs: 0,
      now: SERVER_NOW + 120_000,
      dataUpdatedAt: 0,
    })

    expect(lines.staleAgeLabel).toBeNull()
  })

  it('keeps the facts while dashing the prediction', () => {
    const lines = resolveMeshContactLines({
      entry: entry(),
      live: live({ failedPolls: 2 }),
      skewMs: 0,
      now: SERVER_NOW + 60_000,
      dataUpdatedAt: SERVER_NOW,
    })

    expect(lines.missedLine).toBe('Dropped: 2/3')
    expect(lines.updatedLabel).not.toBe('CACHED STAMP')
  })
})

describe('resolveMeshContactLines — the visibility grace', () => {
  it('holds the caption while the page just became visible', () => {
    const lines = resolveMeshContactLines({
      entry: entry(),
      live: live(),
      skewMs: 0,
      now: SERVER_NOW + 120_000,
      dataUpdatedAt: SERVER_NOW,
      visibleSince: SERVER_NOW + 115_000,
    })

    expect(lines.secondsToNextPoll).toBeNull()
    expect(lines.staleAgeLabel).toBeNull()
  })

  it('reports the true data age once the grace expires', () => {
    const lines = resolveMeshContactLines({
      entry: entry(),
      live: live(),
      skewMs: 0,
      now: SERVER_NOW + 120_000,
      dataUpdatedAt: SERVER_NOW,
      visibleSince: SERVER_NOW + 105_000,
    })

    expect(lines.secondsToNextPoll).toBeNull()
    expect(lines.staleAgeLabel).toBe('Data from 120s ago')
  })
})
