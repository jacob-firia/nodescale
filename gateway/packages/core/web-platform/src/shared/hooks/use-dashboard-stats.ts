// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * useDashboardStats — shared hook for device count / alarm summary.
 *
 * Shared by the dashboard and every pack surface that shows device counts.
 * The response keeps the fields the product's packs add (`zServedDashboardStats`).
 */

import { useQuery } from '@tanstack/react-query'
import { fetchResource } from '../lib/api-client'
import type { z } from 'zod'
import { zServedDashboardStats } from '../api/served-schemas'
import { dashboardKeys } from '../lib/dashboard.keys'

/**
 * Poll cadence. A write anywhere in the app also refreshes these counts at
 * once (the shared post-write refresh), so the clock only has to catch
 * changes the gateway made on its own.
 */
const DASHBOARD_STATS_POLL_MS = 10_000

type ServedDashboardStats = z.infer<typeof zServedDashboardStats>

export function useDashboardStats<TData = ServedDashboardStats>(
  options: {
    enabled?: boolean
    /**
     * Capability-role filter — a canonical role name (`'env_sensor'`,
     * `'meter'`, …), or `!name` for every device
     * WITHOUT that role.
     *
     * Roles are what the backend filters on, and `!` expresses the negation,
     * so one parameter covers every query this hook makes — including roles
     * that never win kind classification, such as a secondary role a device
     * carries beside its kind.
     */
    role?: string
    /**
     * Reads the stats as the caller needs them, as React Query's `select`.
     * A pack types the fields it adds to the stats here; a `select` that
     * throws fails the query.
     */
    select?: (stats: ServedDashboardStats) => TData
  } = {}
) {
  const { enabled = true, role, select } = options
  return useQuery({
    queryKey: dashboardKeys.stats({ role }),
    queryFn: () => {
      const searchParams = new URLSearchParams()
      if (role !== undefined) {
        searchParams.set('role', role)
      }
      const query = searchParams.toString()
      return fetchResource(
        `/monitoring/dashboard${query ? `?${query}` : ''}`,
        zServedDashboardStats
      )
    },
    select,
    enabled,
    refetchInterval: DASHBOARD_STATS_POLL_MS,
    staleTime: DASHBOARD_STATS_POLL_MS - 1000,
  })
}
