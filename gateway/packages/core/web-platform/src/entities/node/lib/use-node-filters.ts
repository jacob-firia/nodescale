// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Assets UI Layer — Filter State Hook
 *
 * Manages filter state synchronized with URL search params.
 * Provides type-safe access to filters and update functions.
 *
 * Lives in ui/ because it depends on react-router-dom's useSearchParams
 * (URL/routing behavior), not server state (useQuery).
 */

import { useCallback, useMemo } from 'react'
import { useSearchParams } from 'react-router-dom'
import type { NodeFilters, NodeSortParams } from '../../../shared/api'

/**
 * Extract filters from URL search params.
 * Converts query string values to typed filter object.
 */
function parseFiltersFromParams(
  searchParams: URLSearchParams
): NodeFilters {
  const filters: NodeFilters = {}

  // Search text filter
  const search = searchParams.get('search')
  if (search) {
    filters.search = search
  }

  // Online status filter
  const online = searchParams.get('online')
  if (online === 'true') {
    filters.online = true
  } else if (online === 'false') {
    filters.online = false
  }

  // Node status filter (single select)
  const status = searchParams.get('status')
  const validStatuses = ['normal', 'alarm', 'acknowledged', 'rtn', 'offline']

  if (status && validStatuses.includes(status)) {
    filters.nodeStatus = status as NodeFilters['nodeStatus']
  }

  // Capability-role filter. The URL vocabulary was already open — `?type=` has
  // always carried a bare string — so this passes it straight through instead
  // of routing three known names into three booleans. A role the app does not
  // know now reaches the backend rather than being silently dropped here.
  const role = searchParams.get('type')
  if (role) {
    filters.role = role
  }

  return filters
}

const VALID_SORT_FIELDS = [
  'name',
  'primaryTemp',
  'lastSeen',
  'nodeStatus',
  'batteryLevel',
  'signalStrength',
  'uptime',
  'activeAlarmCount',
  'tempSensorCount',
  'online',
] as const satisfies readonly NonNullable<NodeSortParams['sortBy']>[]
type ValidSortField = (typeof VALID_SORT_FIELDS)[number]

function isValidSortField(value: string): value is ValidSortField {
  return (VALID_SORT_FIELDS as readonly string[]).includes(value)
}

function isValidSortOrder(value: string): value is 'asc' | 'desc' {
  return value === 'asc' || value === 'desc'
}

/**
 * Update URL search params with new filter values.
 * Removes params with undefined/null values.
 */
function updateParamsWithFilters(
  currentParams: URLSearchParams,
  updates: Partial<NodeFilters>
): URLSearchParams {
  const newParams = new URLSearchParams(currentParams)

  // Handle search
  if (updates.search !== undefined) {
    if (updates.search) {
      newParams.set('search', updates.search)
    } else {
      newParams.delete('search')
    }
  }

  // Handle online status
  if ('online' in updates) {
    if (updates.online === true) {
      newParams.set('online', 'true')
    } else if (updates.online === false) {
      newParams.set('online', 'false')
    } else {
      newParams.delete('online')
    }
  }

  // Handle node status (single select)
  if ('nodeStatus' in updates) {
    if (updates.nodeStatus) {
      const status = Array.isArray(updates.nodeStatus)
        ? updates.nodeStatus[0]
        : updates.nodeStatus
      if (status) {
        newParams.set('status', status)
      } else {
        newParams.delete('status')
      }
    } else {
      newParams.delete('status')
    }
  }

  // Capability role ⇄ the `type` URL param. Both sides are the same open
  // string, so there is no name mapping, and a `type` value and its role
  // always have one spelling for one device type.
  if ('role' in updates) {
    if (updates.role) {
      newParams.set('type', updates.role)
    } else {
      newParams.delete('type')
    }
  }

  return newParams
}

/**
 * Hook for managing asset filters synchronized with URL.
 *
 * @example
 * const { filters, setFilters, clearFilters } = useAssetFilters()
 *
 * // Update single filter
 * setFilters({ search: 'Device 1' })
 *
 * // Update multiple filters
 * setFilters({ online: true, nodeStatus: 'alarm' })
 *
 * // Clear all filters
 * clearFilters()
 */
export function useAssetFilters() {
  const [searchParams, setSearchParams] = useSearchParams()

  // Parse filters from current URL
  const filters = useMemo(
    () => parseFiltersFromParams(searchParams),
    [searchParams]
  )

  // Parse sort from current URL
  const sort = useMemo((): NodeSortParams => {
    const sortBy = searchParams.get('sortBy')
    const sortOrder = searchParams.get('sortOrder')

    return {
      sortBy: sortBy && isValidSortField(sortBy) ? sortBy : undefined,
      sortOrder:
        sortOrder && isValidSortOrder(sortOrder) ? sortOrder : undefined,
    }
  }, [searchParams])

  // Update filters (merges with existing)
  const setFilters = useCallback(
    (updates: Partial<NodeFilters>) => {
      const newParams = updateParamsWithFilters(searchParams, updates)
      setSearchParams(newParams, { replace: true })
    },
    [searchParams, setSearchParams]
  )

  // Update sort
  const setSort = useCallback(
    (newSort: NodeSortParams | null) => {
      setSearchParams(prev => {
        const next = new URLSearchParams(prev)
        if (newSort === null || !newSort.sortBy) {
          next.delete('sortBy')
          next.delete('sortOrder')
        } else {
          next.set('sortBy', newSort.sortBy)
          next.set('sortOrder', newSort.sortOrder ?? 'asc')
        }
        return next
      })
    },
    [setSearchParams]
  )

  // Clear all filters and sort
  const clearFilters = useCallback(() => {
    setSearchParams(new URLSearchParams(), { replace: true })
  }, [setSearchParams])

  return {
    filters,
    sort,
    setFilters,
    setSort,
    clearFilters,
    hasFilters: searchParams.toString().length > 0,
  }
}
