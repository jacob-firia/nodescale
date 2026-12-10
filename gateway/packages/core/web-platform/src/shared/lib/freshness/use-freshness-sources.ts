// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Registration hooks for the header freshness popover. Every one of them takes
 * a timestamp the GATEWAY stamped — `lastSeen` for mesh contact, `observedAt`
 * for a reading from another source.
 *
 * There is deliberately no hook that takes a TanStack Query result. See the
 * module header in `freshness.types.ts` for why fetch age is not freshness.
 */
import { useMemo } from 'react'
import type { Timestamp } from '../timestamp'
import { useRegisterFreshnessSource } from './freshness.context'
import { DEVICE_STALE_AFTER_MS } from './freshness.rules'
import type { FreshnessSource, PollSchedule } from './freshness.types'

/** The contact fields every device-shaped server payload carries. */
export interface ContactBearing {
  /** Gateway's last successful poll of the device. */
  readonly lastSeen?: Timestamp | null
  /** The gateway's reachability verdict. */
  readonly online?: boolean | null
  /**
   * Poll-loop facts. Present on per-device payloads; absent on the fleet
   * summaries, which have no single poll schedule to speak of.
   */
  readonly failedPolls?: number | null
  readonly maxFailedPolls?: number | null
  readonly nextPollAt?: Timestamp | null
  readonly pollIntervalSec?: number | null
}

/**
 * The device-contact source for one device: the gateway's last poll, its
 * online verdict and its poll schedule. Pure, so a list can grade every row by
 * the same rule (`computeFreshnessEntry`) the header dot uses for one device.
 *
 * A payload without the poll fields (a fleet summary) registers no schedule at
 * all rather than a fabricated one -- the colour rule then falls back to the
 * wall clock instead of reporting a confident "0 missed".
 */
export function toDeviceContactSource(
  contact: ContactBearing,
  nodeId?: string | null,
  label = 'Last contact'
): FreshnessSource {
  const failedPolls = contact.failedPolls ?? null
  const maxFailedPolls = contact.maxFailedPolls ?? null
  return {
    key: 'device-contact',
    label,
    nodeId: nodeId ?? null,
    observedAt: contact.lastSeen ?? null,
    online: contact.online ?? null,
    staleAfterMs: DEVICE_STALE_AFTER_MS,
    poll:
      failedPolls !== null && maxFailedPolls !== null
        ? ({
            failedPolls,
            maxFailedPolls,
            nextPollAt: contact.nextPollAt ?? null,
            pollIntervalSec: contact.pollIntervalSec ?? null,
          } as PollSchedule)
        : null,
    drivesDot: true,
  }
}

/**
 * Register one device's mesh-contact age. Drives the header dot: on a
 * device-scoped page the dot IS this device's trustworthiness.
 *
 * Pass `null`/`undefined` while the device query is loading — an unregistered
 * source shows nothing, which beats an "Unknown" that flickers into a value.
 */
export function useDeviceContactFreshness(
  contact: ContactBearing | null | undefined,
  nodeId?: string | null,
  label = 'Last contact'
): void {
  const present = contact != null
  const observedAtMs = contact?.lastSeen?.valueOf() ?? null
  const online = contact?.online ?? null
  const failedPolls = contact?.failedPolls ?? null
  const maxFailedPolls = contact?.maxFailedPolls ?? null
  const nextPollAtMs = contact?.nextPollAt?.valueOf() ?? null
  const pollIntervalSec = contact?.pollIntervalSec ?? null

  const source = useMemo<FreshnessSource | null>(
    () =>
      present ? toDeviceContactSource(contact, nodeId, label) : null,
    // Keyed on the timestamps' VALUES, not the Timestamp objects: Zod mints a
    // fresh instance on every refetch, and depending on identity would rebuild
    // the source (and re-render the provider) on every poll.
    // eslint-disable-next-line react-hooks/exhaustive-deps -- timestamps tracked via their *Ms values
    [
      present,
      label,
      nodeId,
      observedAtMs,
      online,
      failedPolls,
      maxFailedPolls,
      nextPollAtMs,
      pollIntervalSec,
    ]
  )

  useRegisterFreshnessSource(source)
}
