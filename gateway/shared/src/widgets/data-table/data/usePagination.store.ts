// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * usePagination Hook
 *
 * URL-synced pagination state management.
 */

import { useCallback, useMemo } from 'react'
import { useSearchParams } from 'react-router-dom'
import type { PaginationState } from '../domain/data-table.types'

interface UsePaginationOptions {
  /** Total number of items */
  totalItems: number
  /** Default page size (default: 25) */
  defaultPageSize?: number
  /** URL param name for page (default: 'page') */
  pageParam?: string
  /** URL param name for page size (default: 'pageSize') */
  pageSizeParam?: string
}

interface UsePaginationResult {
  pagination: PaginationState
  setPage: (page: number) => void
  setPageSize: (size: number) => void
  resetPage: () => void
}

const DEFAULT_PAGE_SIZE = 25
const MAX_PAGE_SIZE = 100

/**
 * Hook for managing URL-synced pagination.
 *
 * @param options - Pagination options
 * @returns Pagination state and update functions
 */
export function usePagination({
  totalItems,
  defaultPageSize = DEFAULT_PAGE_SIZE,
  pageParam = 'page',
  pageSizeParam = 'pageSize',
}: UsePaginationOptions): UsePaginationResult {
  const [searchParams, setSearchParams] = useSearchParams()

  const pagination = useMemo((): PaginationState => {
    const pageStr = searchParams.get(pageParam)
    const pageSizeStr = searchParams.get(pageSizeParam)

    // Parse and validate page size
    let pageSize = pageSizeStr ? parseInt(pageSizeStr, 10) : defaultPageSize
    if (isNaN(pageSize) || pageSize < 1) {
      pageSize = defaultPageSize
    } else if (pageSize > MAX_PAGE_SIZE) {
      pageSize = MAX_PAGE_SIZE
    }

    // Calculate total pages
    const totalPages = Math.max(1, Math.ceil(totalItems / pageSize))

    // Parse and validate page number
    let page = pageStr ? parseInt(pageStr, 10) : 1
    if (isNaN(page) || page < 1) {
      page = 1
    } else if (totalItems > 0 && page > totalPages) {
      page = totalPages
    }

    return {
      page,
      pageSize,
      totalItems,
      totalPages,
    }
  }, [searchParams, totalItems, defaultPageSize, pageParam, pageSizeParam])

  const setPage = useCallback(
    (page: number) => {
      setSearchParams(prev => {
        const next = new URLSearchParams(prev)
        if (page <= 1) {
          next.delete(pageParam)
        } else {
          next.set(pageParam, String(page))
        }
        return next
      })
    },
    [setSearchParams, pageParam]
  )

  const setPageSize = useCallback(
    (size: number) => {
      setSearchParams(prev => {
        const next = new URLSearchParams(prev)
        // Reset to page 1 when page size changes
        next.delete(pageParam)
        if (size === defaultPageSize) {
          next.delete(pageSizeParam)
        } else {
          next.set(pageSizeParam, String(size))
        }
        return next
      })
    },
    [setSearchParams, pageParam, pageSizeParam, defaultPageSize]
  )

  const resetPage = useCallback(() => {
    setSearchParams(prev => {
      const next = new URLSearchParams(prev)
      next.delete(pageParam)
      return next
    })
  }, [setSearchParams, pageParam])

  return { pagination, setPage, setPageSize, resetPage }
}
