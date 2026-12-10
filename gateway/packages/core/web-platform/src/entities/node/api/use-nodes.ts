// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Node List Query Hook
 *
 * Canonical TanStack Query hook for the paginated node summary list
 * (`GET /nodes`). Lives in the entity layer so any feature/widget can
 * consume it without crossing widget boundaries. Types are inferred from the
 * queryFn, following TkDodo's best practices.
 */

import { useQuery } from '@tanstack/react-query'

import { fetchList } from '../../../shared/lib/api-client'
import { zServedNodeSummary } from '../../../shared/api/served-schemas'
import type {
  PaginationParams,
  NodeFilters,
} from '../../../shared/lib/filters.schema'
import { nodeKeys } from './node.keys'
import { buildNodeEndpoint } from '../lib/node-url-builder'

export interface UseNodesOptions {
  filters?: NodeFilters
  pagination?: PaginationParams
  enabled?: boolean
  /**
   * Poll interval in ms, or `false` for a one-shot fetch. Required: the
   * list carries each device's online state, and with no push channel a
   * list that does not poll shows the fleet as it was when it mounted.
   */
  refetchInterval: number | false
}

/**
 * Fetch a paginated list of node summaries.
 *
 * @example
 * const { data, isLoading } = useNodes({
 *   filters: { online: true },
 *   refetchInterval: 5_000,
 * })
 * // data.items[0].macAddress - camelCase transformed
 */
export function useNodes(options: UseNodesOptions) {
  const { filters, pagination, enabled = true, refetchInterval } = options

  return useQuery({
    queryKey: nodeKeys.list({
      filters,
      page: pagination?.page,
      pageSize: pagination?.pageSize,
    }),
    queryFn: () =>
      fetchList(
        buildNodeEndpoint('/nodes', filters, undefined, pagination),
        zServedNodeSummary
      ),
    enabled,
    refetchInterval,
  })
}
