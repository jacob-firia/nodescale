// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useQuery } from '@tanstack/react-query'
import { fetchList } from '../../../shared/lib/api-client'
import { zServedNodeSummary } from '../../../shared/api/served-schemas'
import { buildNodeEndpoint } from '../lib/node-url-builder'
import { nodeKeys } from './node.keys'
import type {
  NodeFilters,
  NodeSortParams,
} from '../../../shared/lib/filters.schema'

/**
 * Poll cadence for the node summary list.
 *
 * Rebuilding a fleet's worth of summaries is the most expensive request the
 * dashboard makes, so the list polls only while it is mounted (TanStack's
 * default), and a write anywhere in the app refreshes it at once through the
 * shared post-write refresh rather than waiting for this clock.
 */
const NODE_LIST_POLL_MS = 5_000

// ============================================================================
// useAssetsPaginated (consumed by thermal-monitors-container)
// ============================================================================

export interface PaginationOptions {
  page?: number | undefined
  pageSize?: number | undefined
  filters?: NodeFilters | undefined
  sort?: NodeSortParams | undefined
  enablePolling?: boolean | undefined
}

export interface PaginationMetadata {
  page: number
  pageSize: number
  totalPages: number
  totalCount: number
  hasMore: boolean
  isFirstPage: boolean
  isLastPage: boolean
}

export function useAssetsPaginated(options: PaginationOptions = {}) {
  const {
    page = 1,
    pageSize = 25,
    filters,
    sort,
    enablePolling = true,
  } = options

  const query = useQuery({
    queryKey: nodeKeys.list({ filters, sort, page, pageSize }),
    queryFn: () =>
      fetchList(
        buildNodeEndpoint('/nodes', filters, sort, { page, pageSize }),
        zServedNodeSummary
      ),
    refetchInterval: enablePolling ? NODE_LIST_POLL_MS : false,
    // Matched to the poll clock on purpose: a write invalidates this list
    // whatever the window says, so the window's only job is to stop a
    // revisited page from refetching data younger than one poll, so paging
    // back and forth does not cost a full fleet rebuild each way.
    staleTime: enablePolling ? NODE_LIST_POLL_MS : 0,
  })

  const totalCount = query.data?.totalCount ?? 0
  const totalPages = Math.ceil(totalCount / pageSize)
  const hasMore = query.data?.hasMore ?? false
  const isFirstPage = page === 1
  const isLastPage = page >= totalPages

  const pagination: PaginationMetadata = {
    page,
    pageSize,
    totalPages,
    totalCount,
    hasMore,
    isFirstPage,
    isLastPage,
  }

  return {
    ...query,
    pagination,
  }
}
