// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Generic List Query Factory
 *
 * Creates reusable TanStack Query options for any paginated list endpoint.
 * Eliminates per-resource query hooks — just provide the endpoint and schema.
 */

import { queryOptions, keepPreviousData } from '@tanstack/react-query'
import type { z } from 'zod'

import { fetchList } from './api-client'

// ============================================================================
// Types
// ============================================================================

export interface ListQueryParams {
  page: number
  pageSize: number
  sort?: string
  order?: 'asc' | 'desc'
  filters?: Record<string, string | number | boolean | undefined>
}

interface CreateListQueryConfig<TSchema extends z.ZodTypeAny> {
  /** Base query key (e.g., ['nodes']) */
  queryKey: readonly string[]
  /** API endpoint path (e.g., '/nodes') */
  endpoint: string
  /** Zod schema for each item in the list */
  itemSchema: TSchema
  /** Default polling interval in ms (0 = disabled) */
  refetchInterval?: number
}

/**
 * Per-call overrides for one `list()` invocation.
 *
 * The factory is built once at module scope, so anything a *hook* decides —
 * a poll interval that depends on the caller, most of all — cannot be baked
 * into it. These
 * fields deliberately do not reach the query key: they change how often the
 * same list is refetched, not which list it is, and folding them into the key
 * would give every cadence its own cache entry and refetch on every change.
 */
export interface ListQueryOverrides {
  /** Replaces the factory's `refetchInterval`. `false` stops the clock. */
  refetchInterval?: number | false
  /** How long a fetched page counts as fresh. */
  staleTime?: number
}

// ============================================================================
// URL Builder
// ============================================================================

function buildListUrl(endpoint: string, params: ListQueryParams): string {
  const searchParams = new URLSearchParams()

  searchParams.set('page', String(params.page))
  searchParams.set('pageSize', String(params.pageSize))

  if (params.sort) searchParams.set('sort', params.sort)
  if (params.order) searchParams.set('order', params.order)

  if (params.filters) {
    for (const [key, value] of Object.entries(params.filters)) {
      if (value !== undefined && value !== '') {
        searchParams.set(key, String(value))
      }
    }
  }

  const qs = searchParams.toString()
  return qs ? `${endpoint}?${qs}` : endpoint
}

// ============================================================================
// Factory
// ============================================================================

/**
 * Create query options for a paginated list endpoint.
 *
 * Usage:
 * ```ts
 * const nodeListQuery = createListQuery({
 *   queryKey: ['nodes'],
 *   endpoint: '/nodes',
 *   itemSchema: zServedNodeSummary,
 * })
 *
 * // In a component:
 * const { data } = useQuery(nodeListQuery.list({ page: 1, pageSize: 25 }))
 * ```
 */
export function createListQuery<TSchema extends z.ZodTypeAny>(
  config: CreateListQueryConfig<TSchema>
) {
  return {
    /** Query key for the entire resource (for invalidation) */
    all: () => ({ queryKey: [...config.queryKey] }),

    /** Query options for a paginated list with filters/sort */
    list: (params: ListQueryParams, overrides: ListQueryOverrides = {}) =>
      queryOptions({
        queryKey: [...config.queryKey, 'list', params] as const,
        queryFn: () =>
          fetchList(buildListUrl(config.endpoint, params), config.itemSchema),
        placeholderData: keepPreviousData,
        refetchInterval: overrides.refetchInterval ?? config.refetchInterval,
        ...(overrides.staleTime !== undefined && {
          staleTime: overrides.staleTime,
        }),
      }),
  }
}
