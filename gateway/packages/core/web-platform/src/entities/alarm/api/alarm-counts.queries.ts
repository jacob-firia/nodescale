// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Alarm Counts Hook
 *
 * Polling hook for alarm counts, refreshed every 5 seconds — the alarm lists'
 * cadence. The per-device alarm card shows a count badge beside a
 * most-recent-alarm line read from the list; on different clocks the two
 * disagree for up to the slower one. The answer is a few hundred bytes, and
 * the sidebar badge it also drives is how an operator learns of a new alarm.
 */

import { useQuery } from '@tanstack/react-query'
import { fetchResource } from '../../../shared/lib/api-client'
import { zAlarmCountsResponse } from '../../../shared/api/generated/zod.gen'
import { alarmKeys } from './alarm.keys'
import type { AlarmFilters } from '../../../shared/lib/filters.schema'

// ============================================================================
// Constants
// ============================================================================

const POLLING_INTERVAL_MS = 5_000

// ============================================================================
// Types
// ============================================================================

interface UseAlarmCountsOptions {
  /** Enable/disable the query */
  enabled?: boolean
  /** Optional filters (nodeId, role) */
  filters?: Pick<AlarmFilters, 'nodeId' | 'role'>
}

// ============================================================================
// Hook
// ============================================================================

/**
 * Fetch aggregated alarm counts with automatic polling.
 *
 * Polls every 15 seconds to keep sidebar badges up-to-date.
 * Uses TanStack Query's smart caching to share data with dashboard.
 *
 * @param options - Query options and filters
 * @returns Query result with alarm counts
 *
 * @example
 * ```tsx
 * const { data: counts, isLoading } = useAlarmCounts()
 * const totalAlarms = counts?.annunciated ?? 0
 * ```
 */
export function useAlarmCounts(options: UseAlarmCountsOptions = {}) {
  const { enabled = true, filters } = options
  return useQuery({
    queryKey: alarmKeys.countsByFilter(filters),
    queryFn: () => {
      const params = new URLSearchParams()
      if (filters?.nodeId !== undefined)
        params.set('nodeId', filters.nodeId)
      if (filters?.role !== undefined) params.set('role', filters.role)
      const queryString = params.toString()
      const endpoint = queryString
        ? `/alarms/counts?${queryString}`
        : '/alarms/counts'
      // `AlarmCountsResponse` -- what this endpoint actually returns. It was
      // parsed as `AlarmCounts` (the narrower per-node shape used in
      // node responses), and because the two overlap, Zod silently dropped
      // the fields only this one carries: `annunciated` and `byCausality`
      // arrived `undefined` no matter what the gateway sent.
      return fetchResource(endpoint, zAlarmCountsResponse)
    },
    enabled,
    refetchInterval: POLLING_INTERVAL_MS,
    staleTime: POLLING_INTERVAL_MS - 1000, // Prevent unnecessary refetches
  })
}
