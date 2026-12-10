// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Freshness = how old the DATA is, as measured by the gateway.
 *
 * The one rule this module exists to enforce: an observation timestamp comes
 * from the server payload — `status.lastSeen`, `observedAt`, and friends. It is
 * NEVER a browser fetch time (TanStack Query's `dataUpdatedAt`, a
 * `Date.now()` at render). Fetch age answers "how current is my copy of
 * the gateway's answer", which is a transport question the Status line already
 * answers — and on an offline device it reads as the exact opposite of the
 * truth ("Device data: 3s" for a node last heard from ten minutes ago).
 *
 * If a page has no server-side observation time to show, it registers nothing
 * and the popover shows only the transport Status line.
 */
import type { Timestamp } from '../timestamp'

/**
 * `gray` means "the gateway has no answer" — a node it has never polled, a
 * feed that has never reported. Distinct from green: absence, not freshness.
 */
export type FreshnessColor = 'green' | 'yellow' | 'red' | 'gray'

/**
 * What the gateway's poll loop is doing for one device.
 *
 * Contact freshness is judged on MISSED POLLS, never on a wall-clock age. A
 * site polling every 60 s is not stale at 45 s; a site polling every 5 s badly
 * is. One wall-clock threshold cannot serve both: a fixed 30 s rule would keep
 * the slower site permanently amber for no reason.
 */
export interface PollSchedule {
  /** Consecutive polls missed since the last response. */
  failedPolls: number
  /** Misses tolerated before the gateway calls the device offline. */
  maxFailedPolls: number
  /** When the device is next due to be polled; null until it has been polled. */
  nextPollAt: Timestamp | null
  /**
   * Cadence that produced `nextPollAt`. Lets the countdown roll itself forward
   * between server patches — the anchor is excluded from the patch diff, so it
   * would otherwise stall at zero on a device whose data never changes.
   */
  pollIntervalSec: number | null
}

export interface FreshnessSource {
  /** Unique key for this source (e.g. 'device-contact', 'site-feed'). */
  key: string
  /** Row label in the popover (e.g. 'Last contact', 'Site feed'). */
  label: string
  /**
   * When the gateway last observed this data, straight off the API payload.
   * `null` when it never has — rendered as "Unknown", never as an age.
   */
  observedAt: Timestamp | null
  /**
   * The gateway's own reachability verdict for the source, when it has one.
   * `false` forces grey: the UI must not out-vote the gateway's offline call,
   * nor invent one of its own from a client-side threshold.
   */
  online: boolean | null
  /** Age past which a reachable source is reported as drifting (yellow). */
  staleAfterMs: number
  /**
   * Present on device sources. When present it REPLACES `staleAfterMs` as the
   * colour rule and gives the popover its countdown.
   */
  poll?: PollSchedule | null
  /**
   * The node this source speaks for, when it speaks for exactly one.
   *
   * Lets a display go back to the server for the live poll schedule rather than
   * extrapolating from the anchor carried here. Absent on fleet-wide sources,
   * which summarise many devices and so have no single schedule to ask about.
   */
  nodeId?: string | null
  /** Optional second line, e.g. "3 of 41 offline". */
  detail?: string
  /**
   * Whether this source drives the header dot.
   *
   * Device-scoped pages: true — the dot IS that device's trustworthiness.
   * Fleet summaries: false — every row already carries its own status, and one
   * offline node out of forty must not paint the whole header red forever.
   */
  drivesDot: boolean
}

export interface FreshnessEntry extends FreshnessSource {
  /** Age in ms, or `null` when never observed. */
  ageMs: number | null
  color: FreshnessColor
  /** Relative age for the row value: "14s ago" / "3h ago" / "Unknown". */
  ageLabel: string
  /** Absolute site-local time for the row tooltip; `null` when never observed. */
  absoluteLabel: string | null
}
