// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Live read of each mesh's current poll cycle.
 *
 * Two readers share this one query, and they want it at different rates. The
 * header dot needs a colour on every fleet page whether or not anyone is
 * hovering, but that colour can only change when a cycle turns over, so it is
 * read at roughly the cadence the gateway reports it is running at — measured,
 * so a site polling every 75s is not asked sixty times for the same answer, and
 * a fast dev fleet is not left showing a stale one. With two meshes it is the
 * faster mesh's cadence, so neither mesh's dot lags its own cycle. The panel inside the
 * dropdown needs a countdown that ticks, so while it is open it asks every
 * second; it mounts on open and unmounts on close, so that rate exists only
 * while someone is reading it.
 *
 * TanStack refetches a shared query at the shortest interval any of its
 * observers asks for, so the two compose without coordination: opening the
 * dropdown speeds the existing query up, closing it lets it fall back.
 */
import { useQuery, type UseQueryResult } from '@tanstack/react-query'
import { fetchResource } from '../../../shared/lib/api-client'
import { zFleetPollSchedule } from '../../../shared/api/generated/zod.gen'
import type { FleetPollSchedule } from '../../../shared/api/generated/types.gen'
import { fleetPollScheduleKeys } from './fleet-poll-schedule.keys'

/** Matches the tick rate of the countdown it feeds. */
const TICKING_REFETCH_MS = 1000

/**
 * Bounds on the self-tuned cadence. The floor keeps a fast dev fleet (5s
 * cycles) from turning the idle dot into a busy poller; the ceiling keeps a
 * stalled gateway reporting an enormous period from leaving the dot frozen on
 * a colour nobody is checking.
 */
const IDLE_MIN_MS = 10_000
const IDLE_MAX_MS = 60_000

/** Used until a period has been measured — no basis yet for anything better. */
const IDLE_DEFAULT_MS = 30_000

function idleIntervalMs(periodSec: number | null | undefined): number {
  if (periodSec == null || periodSec <= 0) return IDLE_DEFAULT_MS
  return Math.min(Math.max(periodSec * 1000, IDLE_MIN_MS), IDLE_MAX_MS)
}

function fastestPeriodSec(
  schedule: FleetPollSchedule | undefined
): number | null {
  const periods = (schedule?.meshes ?? [])
    .map(mesh => mesh.measuredPeriodSec)
    .filter((period): period is number => period != null && period > 0)
  return periods.length > 0 ? Math.min(...periods) : null
}

export function useFleetPollSchedule({
  enabled = true,
  ticking = false,
}: {
  enabled?: boolean
  ticking?: boolean
} = {}): UseQueryResult<FleetPollSchedule> {
  return useQuery({
    queryKey: fleetPollScheduleKeys.all,
    // No `/api/v1` prefix: fetchResource prepends it.
    queryFn: () => fetchResource('/gateway/poll-schedule', zFleetPollSchedule),
    enabled,
    refetchInterval: ticking
      ? TICKING_REFETCH_MS
      : query => idleIntervalMs(fastestPeriodSec(query.state.data)),
    // The value's whole purpose is to be current; a cached one is a wrong one.
    staleTime: 0,
    // Deliberately retained between hovers, unlike the per-device read. The dot
    // reads this query on every fleet page, so dropping it on unmount would
    // blank the colour and refetch on every navigation.
    // Keeps the panel from blanking on a single dropped request — the previous
    // answer plus local ticking beats an empty popover, and the next response
    // corrects it anyway.
    placeholderData: prev => prev,
    retry: false,
  })
}
