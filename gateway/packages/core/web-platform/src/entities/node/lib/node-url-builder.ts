// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Node URL Builder
 *
 * Pure utility for building node API endpoint URLs
 * with filter, sort, and pagination query parameters.
 */

import { buildPaginationQuery } from '../../../shared/lib/common.schema'
import type {
  NodeFilters,
  NodeSortParams,
  PaginationParams,
} from '../../../shared/lib/filters.schema'

/**
 * Build a node endpoint URL with filter, sort, and pagination query params.
 */
export function buildNodeEndpoint(
  base: string,
  filters?: NodeFilters,
  sort?: NodeSortParams,
  pagination?: PaginationParams
): string {
  const allParams = new URLSearchParams()

  if (filters) {
    if (filters.online !== undefined)
      allParams.set('online', String(filters.online))
    if (filters.nodeStatus !== undefined) {
      const statuses = Array.isArray(filters.nodeStatus)
        ? filters.nodeStatus
        : [filters.nodeStatus]
      for (const status of statuses) {
        allParams.append('nodeStatus', status)
      }
    }
    if (filters.search !== undefined) allParams.set('search', filters.search)
    if (filters.role !== undefined) allParams.set('role', filters.role)
    if (filters.isCommissioned !== undefined)
      allParams.set('isCommissioned', String(filters.isCommissioned))
    if (filters.deviceType !== undefined)
      allParams.set('deviceType', filters.deviceType)
  }

  if (sort) {
    if (sort.sortBy !== undefined) allParams.set('sort', sort.sortBy)
    if (sort.sortOrder !== undefined) allParams.set('order', sort.sortOrder)
  }

  if (pagination) {
    for (const [key, value] of buildPaginationQuery(pagination).entries()) {
      allParams.set(key, value)
    }
  }

  const queryString = allParams.toString()
  return queryString ? `${base}?${queryString}` : base
}
