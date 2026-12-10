// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * useTableSort Hook
 *
 * URL-synced sort state for DataTable — the third member of the trio with
 * `usePagination` and `useTableFilters`, which were already URL-backed. Sort
 * was the one piece of table state living in component state, so drilling into
 * a row and coming back lost it while the filters beside it survived.
 *
 * Putting it in the URL also makes a sorted list linkable and survivable across
 * a browser back/forward, which component state could never do.
 *
 * @example
 * const { sort, setSort } = useTableSort({
 *   defaultSort: { sortBy: 'name', sortOrder: 'asc' },
 *   pageParam: 'page',
 * })
 */

import { useCallback, useMemo, useRef } from 'react'
import { useSearchParams } from 'react-router-dom'
import type { SortConfig } from '../domain/data-table.types'

/** URL param carrying the sorted column key. */
export const SORT_PARAM = 'sort'
/** URL param carrying the direction. */
export const ORDER_PARAM = 'order'

interface UseTableSortOptions {
  /** Sort applied when the URL carries none. */
  defaultSort?: SortConfig | undefined
  /** Page param to clear on a sort change, so the user lands on page 1. */
  pageParam?: string | undefined
}

interface UseTableSortReturn {
  /** Current sort, or null when unsorted and there is no default. */
  sort: SortConfig | null
  /** Write a sort to the URL; null falls back to `defaultSort`. */
  setSort: (sort: SortConfig | null) => void
}

function parseOrder(raw: string | null): 'asc' | 'desc' {
  return raw === 'desc' ? 'desc' : 'asc'
}

export function useTableSort({
  defaultSort,
  pageParam,
}: UseTableSortOptions = {}): UseTableSortReturn {
  const [searchParams, setSearchParams] = useSearchParams()

  const searchParamsRef = useRef(searchParams)
  searchParamsRef.current = searchParams

  const sort = useMemo<SortConfig | null>(() => {
    const sortBy = searchParams.get(SORT_PARAM)
    // A URL may name a column this table no longer has (a shared link that
    // outlived a rename). Validating against the column set here would need
    // the columns, which this hook does not have; the query layer already has
    // to tolerate an unknown key, so it stays the authority.
    if (!sortBy) return defaultSort ?? null
    return { sortBy, sortOrder: parseOrder(searchParams.get(ORDER_PARAM)) }
  }, [searchParams, defaultSort])

  const setSort = useCallback(
    (next: SortConfig | null) => {
      const params = new URLSearchParams(searchParamsRef.current)

      if (next) {
        params.set(SORT_PARAM, next.sortBy)
        params.set(ORDER_PARAM, next.sortOrder)
      } else {
        params.delete(SORT_PARAM)
        params.delete(ORDER_PARAM)
      }

      // Row 40 of the old sort is not row 40 of the new one, so the page index
      // is meaningless after a re-sort. Cleared in the same write as the sort
      // so the two never reach the query as separate states.
      if (pageParam) params.delete(pageParam)

      // `replace`, like the filters: sorting refines the view you are on rather
      // than navigating somewhere new. Pushing would make Back mean "undo my
      // last sort" and bury the page the operator actually came from.
      setSearchParams(params, { replace: true })
    },
    [setSearchParams, pageParam]
  )

  return { sort, setSort }
}
