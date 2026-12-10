// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// The share cut-offs are not defined here. They live in @iot/mesh-condition,
// with the badge's words, so the gateway server's badge, this dashboard and
// any other console that uses the package grade a share alike; the package's tests hold the
// server's Python copy to the same numbers.
import { gradeShare, type ShareGrade } from '@iot/mesh-condition'
import { relativeFromEpochMs } from '../timestamp'
import type {
  FreshnessColor,
  FreshnessEntry,
  FreshnessSource,
  PollSchedule,
} from './freshness.types'

/**
 * Fallback staleness window for a device source without the poll-schedule
 * fields (a fleet summary). A device with a schedule colours on missed polls
 * (`computeContactColor`); this covers the rest, and the gap before the first
 * poll payload arrives. It is deliberately generous: a window near a fast
 * development cadence would turn every gateway polling at 60 s permanently
 * amber.
 */
export const DEVICE_STALE_AFTER_MS = 30_000

export function computeFreshnessColor(
  online: boolean | null,
  ageMs: number | null,
  staleAfterMs: number
): FreshnessColor {
  // The gateway's verdict wins outright — never second-guessed by a threshold.
  // Offline is grey, as on the device's status; red is kept
  // for a mesh share of 60 % or less and for a mesh that is Down.
  if (online === false) return 'gray'
  if (ageMs === null) return 'gray'
  return ageMs > staleAfterMs ? 'yellow' : 'green'
}

/**
 * Colour for a device's mesh contact, from the gateway's own poll loop.
 *
 * Order matters: the gateway's offline verdict is never out-voted, absence of
 * any observation is its own (gray) answer, and only then does the miss count
 * speak. A device missing polls is amber, and one the gateway calls offline is
 * grey. It is never red: red at the miss budget would show for one poll and
 * then turn grey, and red is kept for a mesh share of 60 % or less.
 */
export function computeContactColor(
  online: boolean | null,
  observedAtMs: number | null,
  poll: PollSchedule | null | undefined,
  ageMs: number | null,
  staleAfterMs: number
): FreshnessColor {
  if (online === false) return 'gray'
  if (observedAtMs === null) return 'gray'
  if (!poll) {
    // No poll facts yet — fall back to the wall-clock window.
    return ageMs !== null && ageMs > staleAfterMs ? 'yellow' : 'green'
  }
  return poll.failedPolls > 0 ? 'yellow' : 'green'
}

const SHARE_GRADE_COLOR = {
  healthy: 'green',
  fair: 'yellow',
  degraded: 'red',
} as const satisfies Record<ShareGrade, Exclude<FreshnessColor, 'gray'>>

/**
 * Grade a share of the fleet (0 to 1): above 90% green, above 60% yellow, the
 * rest red. Every mesh indicator on the site uses this one rule -- the fleet
 * poll dot and both bars on the dashboard's mesh card -- so "green" means the
 * same thing wherever an operator sees it.
 */
export function computeFleetShareColor(
  share: number
): Exclude<FreshnessColor, 'gray'> {
  return SHARE_GRADE_COLOR[gradeShare(share)]
}

/**
 * The dot's colour on a page with no single device to speak for: how much of
 * the fleet answered the cycle now being reported.
 *
 * Gray when nothing was asked. A cycle with no targets is every node either
 * offline and not yet due for retry, or inside an expected-reboot window — and
 * "0 of 0" is not a failure to answer, it is an absence of the question. Red
 * there would invent an outage out of an idle loop.
 */
export function computeFleetPollColor(
  replies: number,
  targets: number
): FreshnessColor {
  if (targets <= 0) return 'gray'
  return computeFleetShareColor(replies / targets)
}

/**
 * How far the local clock runs ahead of the gateway's, in milliseconds.
 *
 * Every timestamp the gateway sends is stamped on its clock, so a countdown
 * that subtracts one of them from `Date.now()` is really measuring the gap
 * between two machines. Two operators whose laptops disagree by a minute would
 * see two different countdowns for the same device, and neither would be the
 * one the gateway is actually keeping. Measuring the offset against the
 * server's own `now` -- carried in the same payload -- removes the browser
 * clock from the answer entirely.
 *
 * Network latency lands in this number too, which is the desired behaviour: the
 * payload describes the moment it left the gateway, so counting from then is
 * more accurate than counting from when it arrived.
 */
export function serverClockSkewMs(
  serverNowMs: number,
  receivedAtMs: number
): number {
  return receivedAtMs - serverNowMs
}

/**
 * Seconds until `targetMs`, measured on the gateway's clock.
 *
 * Lets a display tick every second off the local clock while staying pinned to
 * the server's, so the number moves smoothly and still says what the gateway
 * would say if asked at that instant.
 */
export function secondsUntilOnServerClock(
  targetMs: number | null,
  skewMs: number,
  clientNowMs: number
): number | null {
  if (targetMs === null) return null
  const serverNow = clientNowMs - skewMs
  const remaining = (targetMs - serverNow) / 1000
  // Deliberately unclamped, unlike the cached fallback below. The estimate is
  // built from what the poll loop has recently been doing, so overshooting it
  // is a real event worth seeing: on an unsettled mesh the period moves, and a
  // number that stops at zero cannot tell "about to happen" from "seven
  // seconds late". Rounding away from zero so a countdown ticks 2, 1, 0, -1
  // rather than resting on 0 through two different seconds.
  return remaining >= 0 ? Math.ceil(remaining) : Math.floor(remaining)
}

/**
 * How old a live read may grow before its countdown stops being shown.
 *
 * The countdowns tick on the browser clock between refetches, which is honest
 * only while refetches keep landing. When they stop — a backgrounded tab
 * pauses the interval, or the request path dies quietly — the anchor freezes
 * and the display drifts one fictional second per real second, to -120s
 * against a gateway whose true countdown never passes -6s.
 *
 * Ten seconds is ten missed ticks at the 1 s refetch cadence, and comfortably
 * above the few-second round trips a relayed or remote link can take, so a
 * slow-but-alive link never flaps the guard.
 */
export const COUNTDOWN_STALE_AFTER_MS = 10_000

/**
 * Whether a countdown's underlying payload is too old to extrapolate from.
 * Drives the '—' in place of a number. Cause-agnostic on purpose: a
 * countdown computed from an old anchor is fiction whether the reads died
 * or the browser paused them.
 */
export function isCountdownStale(
  clientNowMs: number,
  dataUpdatedAtMs: number
): boolean {
  return clientNowMs - dataUpdatedAtMs > COUNTDOWN_STALE_AFTER_MS
}

/**
 * The stale caption for a countdown whose live read has stalled, or null
 * while the read is keeping pace — or while a visibility grace covers it.
 *
 * Chrome pauses a hidden or occluded page's refetches by design, so on
 * every tab-return (and every popover mount) the payload is legitimately
 * old for the beat it takes the catch-up read to land. Alarming there turns
 * routine window-switching into caption noise: such read gaps are client-side
 * pauses, not failed requests. So the caption waits until the page has been visible for the
 * threshold too; reads that are genuinely dying keep failing through the
 * grace and the caption lands regardless.
 *
 * The reported age is the DATA's age, not the visibility clock's — the
 * reader is told how old the numbers are. All stamps are browser-clock
 * (`Date.now()`, the query's `dataUpdatedAt`), so server skew cancels out.
 * Age is in seconds, never minutes — the same rule the countdowns follow.
 */
export function countdownStaleLabel(
  clientNowMs: number,
  dataUpdatedAtMs: number,
  visibleSinceMs = 0
): string | null {
  if (!isCountdownStale(clientNowMs, dataUpdatedAtMs)) return null
  if (clientNowMs - visibleSinceMs <= COUNTDOWN_STALE_AFTER_MS) return null
  const ageMs = clientNowMs - dataUpdatedAtMs
  return `Data from ${Math.floor(ageMs / 1000)}s ago`
}

/**
 * Always seconds, never minutes: the requirement is explicit. A poll loop
 * measured in minutes still counts down in seconds, because the number an
 * operator is waiting on is "how long until this refreshes", and "1m" hides
 * whether that is 61 seconds or 119.
 */
export function formatNextPoll(seconds: number | null): string | null {
  return seconds === null ? null : `Next poll: ${seconds}s`
}

/**
 * Miss budget as the operator reads it. At the budget the device is offline,
 * and saying "Dropped: 3/3" buries that behind arithmetic.
 */
export function formatMissedPolls(
  poll: PollSchedule | null | undefined
): string | null {
  if (!poll || poll.maxFailedPolls <= 0) return null
  if (poll.failedPolls >= poll.maxFailedPolls) return 'OFFLINE'
  if (poll.failedPolls <= 0) return null
  return `Dropped: ${poll.failedPolls}/${poll.maxFailedPolls}`
}

export function computeFreshnessEntry(
  source: FreshnessSource,
  now: number
): FreshnessEntry {
  const observedAtMs = source.observedAt?.valueOf() ?? null
  const ageMs = observedAtMs === null ? null : Math.max(0, now - observedAtMs)

  return {
    ...source,
    ageMs,
    color: source.poll
      ? computeContactColor(
          source.online,
          observedAtMs,
          source.poll,
          ageMs,
          source.staleAfterMs
        )
      : computeFreshnessColor(source.online, ageMs, source.staleAfterMs),
    ageLabel:
      observedAtMs === null
        ? 'Unknown'
        : relativeFromEpochMs(observedAtMs, now),
    // "10m ago" says how stale; an absolute stamp says WHEN, which is the
    // question an operator actually has in front of a dead node — and the only
    // one that can be lined up against a device clock or a log line.
    absoluteLabel: source.observedAt?.format('absolute') ?? null,
  }
}
