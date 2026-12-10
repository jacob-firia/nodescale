// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Node Query Key Factory
 *
 * Cross-route key factory used by assets, site-map, commissioning,
 * settings, on-guard, and shared hooks.
 *
 * @see https://tkdodo.eu/blog/effective-react-query-keys
 */

import type {
  NodeFilters,
  NodeSortParams,
} from '../../../shared/lib/filters.schema'

/** Larger than any fleet; the gateway's list route caps `pageSize` here. */
export const ALL_NODES_PAGE_SIZE = 9999

export const nodeKeys = {
  all: ['nodes'] as const,
  lists: () => [...nodeKeys.all, 'list'] as const,
  list: (params?: {
    filters?: NodeFilters
    sort?: NodeSortParams
    page?: number
    pageSize?: number
  }) => [...nodeKeys.lists(), params ?? {}] as const,
  /**
   * Every node on one page, for the two maps. One key for one request:
   * both maps once shared `list({})` while one asked for every row and the
   * other for the default page of 25, so whichever fetched last decided how
   * many markers the other drew.
   */
  allOnOnePage: () =>
    [...nodeKeys.lists(), { pageSize: ALL_NODES_PAGE_SIZE }] as const,
  details: () => [...nodeKeys.all, 'detail'] as const,
  detail: (id: string) => [...nodeKeys.details(), id] as const,
  temperatureTrends: () => [...nodeKeys.all, 'temperature-trends'] as const,
  temperatureTrendsDetail: (id: string, hours: number = 24) =>
    [...nodeKeys.temperatureTrends(), id, { hours }] as const,
}
