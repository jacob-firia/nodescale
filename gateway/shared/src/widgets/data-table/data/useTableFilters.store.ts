// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * useTableFilters Hook
 *
 * Generic URL-synced filter state management for DataTable.
 * Provides type-safe filter access, debounced updates, and URL persistence.
 *
 * @example
 * const { filters, setFilter, setFilters, clearFilters, hasFilters } = useTableFilters<NodeFilters>({
 *   config: assetFilterConfig,
 *   pageParam: 'page',
 * })
 */

import { useCallback, useMemo, useRef } from 'react'
import { useSearchParams } from 'react-router-dom'
import type {
  FilterConfig,
  FilterDefinition,
} from '../domain/data-table.filter.types'
import {
  parseAndValidateFilterValue,
  serializeFilterValue,
} from '../domain/data-table.filter-validation.rules'
import { isFilterValueActive } from '../domain/data-table.utils.rules'

interface UseTableFiltersOptions<TFilter extends object> {
  /** Filter configuration */
  config: FilterConfig<TFilter>
  /** URL param name for pagination page — deleted on filter change to reset to page 1 */
  pageParam?: string
}

interface UseTableFiltersReturn<TFilter extends object> {
  /** Current filter values */
  filters: TFilter
  /** Update a single filter */
  setFilter: <K extends keyof TFilter>(key: K, value: TFilter[K]) => void
  /** Update multiple filters at once */
  setFilters: (updates: Partial<TFilter>) => void
  /** Clear all filters */
  clearFilters: () => void
  /** Whether any filters are active */
  hasFilters: boolean
}

/**
 * Get URL parameter name for a filter
 */
function getUrlParam(def: FilterDefinition): string {
  return def.urlParam ?? def.key
}

/**
 * Hook for managing table filters synchronized with URL.
 *
 * Features:
 * - URL persistence via search params
 * - Type-safe filter access
 * - Page reset callback on filter change
 * - Batch updates support
 */
export function useTableFilters<TFilter extends object>({
  config,
  pageParam,
}: UseTableFiltersOptions<TFilter>): UseTableFiltersReturn<TFilter> {
  const [searchParams, setSearchParams] = useSearchParams()

  const searchParamsRef = useRef(searchParams)
  searchParamsRef.current = searchParams

  // Parse filters from current URL
  const filters = useMemo(() => {
    const result: Record<string, unknown> = {}

    for (const def of config.filters) {
      const urlParam = getUrlParam(def)
      const urlValue = searchParams.get(urlParam)

      if (urlValue === null && def.defaultValue !== undefined) {
        // No URL param present — use the configured default
        result[def.key] = def.defaultValue
      } else {
        const value = parseAndValidateFilterValue(def, urlValue)
        if (value !== undefined) {
          result[def.key] = value
        }
      }
    }

    return result as TFilter
  }, [config.filters, searchParams])

  // Check if any filters are changed from their defaults
  const hasFilters = useMemo(() => {
    return config.filters.some(def => {
      const value = filters[def.key as keyof TFilter]
      if (!isFilterValueActive(value)) return false
      // A filter at its default value is not considered "changed"
      if (def.defaultValue !== undefined && value === def.defaultValue)
        return false
      return true
    })
  }, [config.filters, filters])

  // Update multiple filters at once
  const setFilters = useCallback(
    (updates: Partial<TFilter>) => {
      const newParams = new URLSearchParams(searchParamsRef.current)

      for (const def of config.filters) {
        const key = def.key as keyof TFilter
        if (key in updates) {
          const urlParam = getUrlParam(def)
          const serialized = serializeFilterValue(updates[key])
          if (serialized === null) {
            newParams.delete(urlParam)
          } else {
            newParams.set(urlParam, serialized)
          }
        }
      }

      // Reset pagination atomically with the filter change
      if (pageParam) {
        newParams.delete(pageParam)
      }

      setSearchParams(newParams, { replace: true })
    },
    [config.filters, setSearchParams, pageParam]
  )

  // Update a single filter
  const setFilter = useCallback(
    <K extends keyof TFilter>(key: K, value: TFilter[K]) => {
      const update = { [key]: value } as unknown as Partial<TFilter>
      setFilters(update)
    },
    [setFilters]
  )

  // Clear all filters
  const clearFilters = useCallback(() => {
    const newParams = new URLSearchParams(searchParamsRef.current)

    for (const def of config.filters) {
      const urlParam = getUrlParam(def)
      newParams.delete(urlParam)
    }

    // Reset pagination atomically
    if (pageParam) {
      newParams.delete(pageParam)
    }

    setSearchParams(newParams, { replace: true })
  }, [config.filters, setSearchParams, pageParam])

  return {
    filters,
    setFilter,
    setFilters,
    clearFilters,
    hasFilters,
  }
}
