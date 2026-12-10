// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * What the fleet poll-cycle panel says about one mesh, resolved from the live read.
 *
 * Kept separate from the component for the same reason `mesh-contact-panel.rules.ts`
 * is: the interesting part is a small derivation over a payload that can be
 * absent or incomplete, and it is worth asserting its outputs without driving a
 * hover interaction to get at them.
 *
 * The panel shows two things: a count of devices responding this cycle, which
 * resets to zero each cycle, and a countdown in seconds until the next cycle is
 * predicted to *begin*, not end. The two differ by a whole sweep
 * duration, which on a large mesh is most of a minute.
 */
import {
  computeFleetPollColor,
  countdownStaleLabel,
  isCountdownStale,
  secondsUntilOnServerClock,
} from '../../lib/freshness'
import type { FreshnessColor } from '../../lib/freshness'
import type { MeshPollSchedule } from '../../api/generated/types.gen'

export interface FleetPollLines {
  /** 'Poll replies' value, e.g. '38/102 (37%)'. Null before the first cycle. */
  repliesLabel: string | null
  /**
   * A sweep is walking the fleet right now, so `repliesLabel` is still
   * filling. This is what reconciles the count with the dot: mid-sweep the
   * panel shows a progress indicator beside the count ("in flight, don't
   * grade it"), and between sweeps the frozen tally IS the number the dot was
   * graded from, so the dot's glyph can sit beside it truthfully. Straight
   * from the payload — a reader cannot derive it from the counts, because a
   * cycle that ended at 6/9 and a sweep sitting at 6/9 are identical numbers.
   */
  sweepInProgress: boolean
  /**
   * 'Next poll cycle' value, e.g. '13s' — or '-7s' once the cycle has overrun
   * the prediction. Null while the period is unknown.
   */
  nextCycleLabel: string | null
  /**
   * 'Data from 42s ago' once the live read behind the countdown has stalled,
   * null while it is keeping pace. When set, `nextCycleLabel` reads '—': the
   * countdown ticks on the browser clock between refetches, which is honest
   * only while refetches keep landing — on a frozen anchor it drifts one
   * fictional second per real second.
   */
  staleAgeLabel: string | null
  /** The mesh's dot colour: how much of it answered on its last full cycle. */
  color: FreshnessColor
}

/** `38/102 (37%)`, or null when nothing was asked of anyone. */
function countLabel(replies: number, targets: number): string | null {
  if (targets <= 0) return null
  return `${replies}/${targets} (${percentLabel(replies, targets)})`
}

/**
 * Whole percent, so the panel reads as the spec wrote it — `38/102 (37%)`.
 *
 * Truncated rather than rounded, and deliberately: rounding lets 101 of 102
 * print as `100%` beside a count that plainly is not all of them, which reads
 * as a rendering bug at exactly the moment an operator is checking whether one
 * device is missing.
 */
function percentLabel(replies: number, targets: number): string {
  return `${Math.floor((replies / targets) * 100)}%`
}

export function resolveFleetPollLines({
  live,
  skewMs,
  now,
  dataUpdatedAt = now,
  visibleSince = 0,
}: {
  /** One mesh's cycle; each mesh is polled, and read, by itself. */
  live: MeshPollSchedule | undefined
  skewMs: number
  now: number
  /**
   * The query's own receipt stamp for `live` (browser clock, like `now`).
   * Defaults to `now` — treat the payload as just-fetched — for callers
   * reasoning about payload content rather than transport.
   */
  dataUpdatedAt?: number
  /**
   * When the page/popover last became visible (browser clock, like `now`).
   * The caption waits out a grace from this stamp too, so a tab-return or
   * fresh mount is not alarmed about while the catch-up read lands.
   * Defaults to 0 — no visibility information; caption on data age alone.
   */
  visibleSince?: number
}): FleetPollLines {
  if (!live) {
    return {
      repliesLabel: null,
      sweepInProgress: false,
      nextCycleLabel: null,
      staleAgeLabel: null,
      color: 'gray',
    }
  }

  // Null when nothing was asked — every node offline and none yet due for
  // retry, or the whole fleet inside an expected-reboot window. Reporting
  // '0/0 (0%)' would dress an idle loop up as a total failure to answer.
  const repliesLabel = countLabel(live.pollReplies, live.pollTargets)

  const seconds = secondsUntilOnServerClock(
    live.nextCycleAt?.valueOf() ?? null,
    skewMs,
    now
  )

  // Runs negative, matching the per-device countdown rather than stopping at
  // zero. The prediction comes from the last three cycles, so overshooting it
  // is the fleet-scope statement that this sweep is running long — and how far
  // past the estimate it has gone is the part no other number on the panel
  // carries. The reply count says a round is still filling; it cannot say
  // whether that round is a second from landing or half a minute over.
  // Dash and caption decide separately. The dash is about the DATA — a
  // countdown computed from an old anchor is fiction no matter why the
  // anchor is old — and it keeps the row, so the missing number is visibly
  // a state and not a layout change. The caption is about whether the
  // oldness is alarming, which it is not during the visibility grace. The
  // counts survive either way: stamped facts, old but not fiction.
  const dataStale = isCountdownStale(now, dataUpdatedAt)
  const staleAgeLabel = countdownStaleLabel(now, dataUpdatedAt, visibleSince)

  const nextCycleLabel =
    seconds === null ? null : dataStale ? '—' : `${seconds}s`

  return {
    repliesLabel,
    sweepInProgress: live.sweepInProgress,
    nextCycleLabel,
    staleAgeLabel,
    // The count above is this cycle's progress; the colour is the last cycle's
    // verdict. Two numbers, deliberately, because a ratio that is still filling
    // is not yet a statement about the fleet.
    color: computeFleetPollColor(live.completedReplies, live.completedTargets),
  }
}
