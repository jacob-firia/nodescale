// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Timestamp } from './timestamp'
import { formatTimeRemaining } from './format-time-remaining'

interface HoldEnd {
  /**
   * When the hold ends, as the gateway states it — null when the device
   * reports no deadline.
   */
  readonly holdUntil: Timestamp | string | null | undefined
  readonly remainingSeconds: number | null | undefined
}

/**
 * The words for a running hold's end: "until 3:15 PM · 12m left".
 *
 * A device saves its manual hold as a clock time, so the surface can say
 * when it ends and not only how long is left. A maintenance hold is a
 * duration with no saved end, and gets the time left alone. Empty when
 * nothing is running, so a caller can hide the row on the same test it
 * already uses for the countdown.
 */
export function formatHoldEnd({
  holdUntil,
  remainingSeconds,
}: HoldEnd): string {
  const left = formatTimeRemaining(remainingSeconds)
  if (left === '') return ''
  if (holdUntil == null) return `${left} left`
  // A Timestamp is used as-is. Its toString() is the site-timezone *display*
  // form ("Sep 4, 2026, 8:15:00 PM"), so parsing that back re-reads a formatted
  // local time as if it were UTC and lands hours away from the real deadline —
  // wrong quietly, and beside a correct clock elsewhere on the same card.
  const at = (
    holdUntil instanceof Timestamp ? holdUntil : new Timestamp(holdUntil)
  ).format('time')
  return `until ${at} · ${left} left`
}
