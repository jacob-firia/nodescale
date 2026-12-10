// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * useDataTable — Orchestration hook for DataTable.
 *
 * Composes pagination, filtering, sorting, and data fetching into a single
 * hook whose return value can be spread onto <DataTable />.
 *
 * Usage:
 * ```tsx
 * const table = useDataTable({
 *   useQueryFn: (params) => useQuery(nodeListQuery.list(params)),
 *   filterConfig: assetFilterConfig,
 *   defaultSort: { sortBy: 'name', sortOrder: 'asc' },
 *   defaultPageSize: 25,
 * })
 *
 * <DataTable {...table.tableProps} columns={columns} renderCard={Card} />
 * ```
 */

import { useMemo, useCallback } from 'react'
import type { UseQueryResult } from '@tanstack/react-query'

import { usePagination } from './usePagination.store'
import { useTableFilters } from './useTableFilters.store'
import { useTableSort } from './useTableSort.store'
import type { SortConfig, PaginationState } from '../domain/data-table.types'
import type { FilterConfig } from '../domain/data-table.filter.types'

// ============================================================================
// Types
// ============================================================================

/** The shape of data returned by paginated list queries. */
interface ListData<T> {
  items: T[]
  totalCount: number
  hasMore: boolean
  page: number
  pageSize: number
  filterCounts?: Record<string, Record<string, number>> | null
}

/** Params passed to the query function. */
export interface DataTableQueryParams {
  page: number
  pageSize: number
  sort?: string
  order?: 'asc' | 'desc'
  filters?: Record<string, string | number | boolean | undefined>
}

interface UseDataTableConfig<T, TFilter extends object> {
  /** TanStack Query hook that accepts params and returns query result */
  useQueryFn: (params: DataTableQueryParams) => UseQueryResult<ListData<T>>
  /** Declarative filter configuration */
  filterConfig?: FilterConfig<TFilter>
  /** Default sort (column + direction) */
  defaultSort?: SortConfig
  /** Default page size */
  defaultPageSize?: number
  /** Page size options for the dropdown */
  pageSizeOptions?: number[]
  /** Hidden filters not shown in UI but sent to API */
  hiddenFilters?: Partial<TFilter>
}

interface UseDataTableReturn<T, TFilter extends object> {
  /** Spread these onto <DataTable /> */
  tableProps: {
    data: T[]
    pagination: PaginationState
    onPageChange: (page: number) => void
    onPageSizeChange: (size: number) => void
    pageSizeOptions?: number[] | undefined
    sorting: SortConfig | null
    onSortChange: (sort: SortConfig | null) => void
    isLoading: boolean
    isFetching: boolean
    /** True until the query has produced an answer (data or error). */
    isPending: boolean
    error: Error | null
    filterConfig?: FilterConfig<TFilter> | undefined
    filters?: TFilter | undefined
    onFiltersChange?: ((updates: Partial<TFilter>) => void) | undefined
    onClearFilters?: (() => void) | undefined
    totalCount?: number | undefined
    serverFilterCounts?: Record<string, Record<string, number>> | undefined
  }
  /** The raw query result for advanced use cases */
  query: UseQueryResult<ListData<T>>
  /** Current filters for external use */
  filters: TFilter
  /** Set a single filter */
  setFilter: <K extends keyof TFilter>(key: K, value: TFilter[K]) => void
}

// ============================================================================
// Constants
// ============================================================================

const EMPTY_FILTER_CONFIG: FilterConfig<Record<string, unknown>> = {
  filters: [],
}

// ============================================================================
// Hook
// ============================================================================

export function useDataTable<
  T,
  TFilter extends object = Record<string, unknown>,
>(config: UseDataTableConfig<T, TFilter>): UseDataTableReturn<T, TFilter> {
  const {
    useQueryFn,
    filterConfig,
    defaultSort,
    defaultPageSize = 25,
    pageSizeOptions,
    hiddenFilters,
  } = config

  // --- Sorting (URL-synced, like the filters and pagination below) ---
  const { sort, setSort } = useTableSort({ defaultSort, pageParam: 'page' })

  // --- Pagination ---
  const { pagination, setPage, setPageSize } = usePagination({
    totalItems: 0,
    defaultPageSize,
  })

  // --- Filters ---
  const effectiveFilterConfig = (filterConfig ??
    EMPTY_FILTER_CONFIG) as FilterConfig<TFilter>
  const { filters, setFilter, setFilters, clearFilters } =
    useTableFilters<TFilter>({
      config: effectiveFilterConfig,
      pageParam: 'page',
    })

  // --- Build query params ---
  const queryParams = useMemo<DataTableQueryParams>(() => {
    const merged = hiddenFilters ? { ...filters, ...hiddenFilters } : filters

    const filterRecord: Record<string, string | number | boolean | undefined> =
      {}
    for (const [key, value] of Object.entries(
      merged as Record<string, unknown>
    )) {
      if (value !== undefined && value !== null && value !== '') {
        filterRecord[key] = value as string | number | boolean
      }
    }

    return {
      page: pagination.page,
      pageSize: pagination.pageSize,
      ...(sort && { sort: sort.sortBy, order: sort.sortOrder }),
      filters: filterRecord,
    }
  }, [pagination.page, pagination.pageSize, sort, filters, hiddenFilters])

  // --- Data fetching ---
  const query = useQueryFn(queryParams)

  // --- Derived state ---
  const data = query.data
  const effectivePagination = useMemo<PaginationState>(
    () => ({
      page: data?.page ?? pagination.page,
      pageSize: data?.pageSize ?? pagination.pageSize,
      totalItems: data?.totalCount ?? 0,
      totalPages: data ? Math.ceil(data.totalCount / data.pageSize) : 0,
    }),
    [data, pagination.page, pagination.pageSize]
  )

  const serverFilterCounts = data?.filterCounts ?? undefined

  // --- Callbacks ---
  // `setSort` clears the page param in the same URL write, so there is no
  // separate `setPage(1)` here — two writes in one tick would race.
  const handleFiltersChange = useCallback(
    (updates: Partial<TFilter>) => {
      setFilters(updates)
    },
    [setFilters]
  )

  return {
    tableProps: {
      data: data?.items ?? [],
      pagination: effectivePagination,
      onPageChange: setPage,
      onPageSizeChange: setPageSize,
      pageSizeOptions,
      sorting: sort,
      onSortChange: setSort,
      isLoading: query.isLoading,
      isFetching: query.isFetching,
      // `isLoading` is `isPending && isFetching`, so it goes false the moment a
      // fetch stops for any reason — including an in-flight fetch that is
      // cancelled and leaves the query back at `pending` with no data. Passing
      // `isPending` separately lets the table tell "no answer yet" apart from
      // "answered, and the answer was empty". See DataTable's `isUnsettled`.
      isPending: query.isPending,
      error: query.error,
      ...(filterConfig && {
        filterConfig,
        filters,
        onFiltersChange: handleFiltersChange,
        onClearFilters: clearFilters,
        totalCount: data?.totalCount,
        serverFilterCounts: serverFilterCounts ?? undefined,
      }),
    },
    query,
    filters,
    setFilter,
  }
}
