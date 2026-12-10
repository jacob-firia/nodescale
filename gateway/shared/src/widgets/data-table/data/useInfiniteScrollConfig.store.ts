// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * useInfiniteScrollConfig Hook
 *
 * Helper hook to convert TanStack Query useInfiniteQuery result to InfiniteScrollConfig.
 * Simplifies integration between infinite queries and DataTable's infinite scroll feature.
 *
 * @example
 * ```tsx
 * const { data, fetchNextPage, hasNextPage, isFetchingNextPage } = useInfiniteQuery(...)
 *
 * const infiniteScroll = useInfiniteScrollConfig({
 *   enabled: isMobile,
 *   fetchNextPage,
 *   hasNextPage: hasNextPage ?? false,
 *   isFetchingNextPage,
 *   estimatedCardHeight: 140,
 * })
 *
 * <DataTable
 *   data={data?.pages.flatMap(p => p.items) ?? []}
 *   infiniteScroll={infiniteScroll}
 *   {...otherProps}
 * />
 * ```
 */

import { useMemo } from 'react'
import type { InfiniteScrollConfig } from '../domain/data-table.types'

interface UseInfiniteScrollConfigParams {
  /** Whether infinite scroll is enabled (typically based on isMobile) */
  enabled: boolean
  /** TanStack Query's fetchNextPage function */
  fetchNextPage: () => void
  /** Whether there are more pages available */
  hasNextPage: boolean
  /** Whether currently fetching the next page */
  isFetchingNextPage: boolean
  /** Estimated card height for virtualization (default: 120) */
  estimatedCardHeight?: number
  /** Distance from bottom to trigger load more (default: 200) */
  loadMoreThreshold?: number
}

/**
 * Converts TanStack Query infinite query state to InfiniteScrollConfig.
 *
 * @param params - Parameters from useInfiniteQuery and configuration
 * @returns InfiniteScrollConfig for DataTable's infiniteScroll prop
 */
export function useInfiniteScrollConfig({
  enabled,
  fetchNextPage,
  hasNextPage,
  isFetchingNextPage,
  estimatedCardHeight,
  loadMoreThreshold,
}: UseInfiniteScrollConfigParams): InfiniteScrollConfig {
  return useMemo(
    () => ({
      enabled,
      onLoadMore: fetchNextPage,
      hasMore: hasNextPage,
      isLoadingMore: isFetchingNextPage,
      ...(estimatedCardHeight !== undefined && { estimatedCardHeight }),
      ...(loadMoreThreshold !== undefined && { loadMoreThreshold }),
    }),
    [
      enabled,
      fetchNextPage,
      hasNextPage,
      isFetchingNextPage,
      estimatedCardHeight,
      loadMoreThreshold,
    ]
  )
}
