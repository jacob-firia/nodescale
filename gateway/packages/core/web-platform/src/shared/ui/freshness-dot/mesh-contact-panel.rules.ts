// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * What the mesh-contact panel says, resolved from the live poll schedule.
 *
 * Kept separate from the component for the same reason `freshness-dot.rules.ts`
 * is: the interesting part here is a small state machine over two sources of
 * truth — a live read of the gateway's poll loop, and the cached device payload
 * to fall back on — and it is worth being able to assert its outputs without
 * driving a hover interaction to get at them.
 */
import {
  countdownStaleLabel,
  formatMissedPolls,
  isCountdownStale,
  secondsUntilOnServerClock,
} from '../../lib/freshness'
import type { FreshnessEntry } from '../../lib/freshness'
import type { NodePollSchedule } from '../../api/generated/types.gen'

export interface MeshContactLines {
  /** Absolute stamp of the gateway's last contact, or 'Unknown'. */
  updatedLabel: string
  /**
   * Seconds until the next poll, or null when there is nothing to count to.
   *
   * Negative once the estimate has been overshot, and only on the live read:
   * the number keeps counting rather than resting on zero, so "due about now"
   * and "overdue by nine seconds" are not the same reading.
   *
   * Runs through an in-flight attempt rather than being replaced by a word.
   * The gateway stamps its anchor when the sweep reaches a node, not when the
   * reply lands, so during that window this already reports the next cycle —
   * a poll whose verdict is still pending reads as a fresh countdown, and the
   * miss line is what says the previous attempt failed.
   */
  secondsToNextPoll: number | null
  /**
   * Whether the live payload is too old to extrapolate a countdown from.
   * The panel keeps the "Next poll" row and dashes its value, so the
   * missing number reads as a state, not a layout change. Can be true with
   * a null `staleAgeLabel` — the visibility grace silences the caption but
   * never un-dashes the number.
   */
  countdownStale: boolean
  /**
   * The device has a poll schedule, but the live read has not landed yet. The
   * panel keeps the "Next poll" row and dashes its value. False when there is
   * no schedule at all, so the row is left out rather than dashed forever.
   */
  countdownPending: boolean
  /**
   * 'Could not read the poll schedule' when the live read failed before it
   * ever answered, else null. A read that fails after answering keeps its
   * last value and is reported by `staleAgeLabel` instead.
   */
  liveErrorLabel: string | null
  /** 'Dropped: N/M', 'OFFLINE', or null when nothing has been missed. */
  missedLine: string | null
  /**
   * 'Data from 42s ago' once the live read has stalled, null while it keeps
   * pace — and always null on the cached fallback, which has no live read to
   * be stale. When set, `secondsToNextPoll` is null and the panel dashes the
   * countdown instead of extrapolating from a frozen anchor.
   */
  staleAgeLabel: string | null
}

export function resolveMeshContactLines({
  entry,
  live,
  skewMs,
  now,
  dataUpdatedAt = now,
  visibleSince = 0,
  liveFailed = false,
}: {
  entry: FreshnessEntry
  live: NodePollSchedule | undefined
  /** The live read errored. Only reported while there is no live answer. */
  liveFailed?: boolean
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
   * The caption waits out a grace from this stamp too. Defaults to 0 — no
   * visibility information; caption on data age alone.
   */
  visibleSince?: number
}): MeshContactLines {
  // The cached payload still supplies the miss line and the contact stamp
  // until the live read lands. It never supplies the countdown: its anchor is
  // from whatever payload landed last, and counting from it would show a
  // positive number for a moment that the live read then replaces with a
  // negative one.
  const fallback = entry.poll
  const countdownPending = !live && fallback?.nextPollAt != null

  // Dash and caption decide separately: old data always dashes the countdown,
  // but the caption waits out the visibility grace (see countdownStaleLabel).
  const dataStale = live ? isCountdownStale(now, dataUpdatedAt) : false
  const staleAgeLabel = live
    ? countdownStaleLabel(now, dataUpdatedAt, visibleSince)
    : null

  const secondsToNextPoll =
    live && !dataStale
      ? secondsUntilOnServerClock(
          live.nextPollAt?.valueOf() ?? null,
          skewMs,
          now
        )
      : null

  const missedLine = live
    ? formatMissedPolls({
        failedPolls: live.failedPolls,
        maxFailedPolls: live.maxFailedPolls,
        nextPollAt: live.nextPollAt,
        pollIntervalSec: live.pollIntervalSec,
      })
    : formatMissedPolls(fallback)

  return {
    updatedLabel:
      live?.lastSeen?.format('absolute') ?? entry.absoluteLabel ?? 'Unknown',
    secondsToNextPoll,
    countdownStale: dataStale,
    countdownPending,
    liveErrorLabel:
      liveFailed && !live ? 'Could not read the poll schedule' : null,
    missedLine,
    staleAgeLabel,
  }
}
