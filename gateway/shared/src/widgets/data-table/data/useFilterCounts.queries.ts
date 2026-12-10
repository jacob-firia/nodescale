// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * useFilterCounts Hook
 *
 * Calculates filter option counts from data array based on filter configuration.
 * Counts are memoized to prevent recalculation on every render.
 */

import { useMemo } from 'react'
import type {
  FilterConfig,
  FilterCounts,
} from '../domain/data-table.filter.types'
import { computeFilterCounts } from '../domain/data-table.filter-counts.rules'

interface UseFilterCountsOptions<
  TData extends Record<string, unknown>,
  TFilter extends object,
> {
  /** Filter configuration */
  config: FilterConfig<TFilter>
  /** Data array to count */
  data: TData[]
  /** Server-provided counts (takes precedence over client computation) */
  serverCounts?: Record<string, Record<string, number>> | undefined
}

interface UseFilterCountsReturn {
  /** Counts organized by filter key and option value */
  counts: FilterCounts
}

/**
 * Hook for computing filter option counts from data.
 *
 * Server-provided counts always take precedence. Client-side computation
 * is a fallback that iterates the local data array.
 */
export function useFilterCounts<
  TData extends Record<string, unknown>,
  TFilter extends object,
>({
  config,
  data,
  serverCounts,
}: UseFilterCountsOptions<TData, TFilter>): UseFilterCountsReturn {
  const counts = useMemo(() => {
    if (serverCounts) {
      return serverCounts
    }
    return computeFilterCounts(config.filters, data)
  }, [config.filters, data, serverCounts])

  return { counts }
}
