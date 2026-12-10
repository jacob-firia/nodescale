// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Alarm Query Key Factory
 *
 * Cross-route key factory used by shared hooks, on-guard, and settings.
 *
 * @see https://tkdodo.eu/blog/effective-react-query-keys
 */

import type {
  AlarmFilters,
  AlarmSortParams,
} from '../../../shared/lib/filters.schema'

export const alarmKeys = {
  all: ['alarms'] as const,
  lists: () => [...alarmKeys.all, 'list'] as const,
  list: (params?: {
    filters?: AlarmFilters
    sort?: AlarmSortParams
    page?: number
    pageSize?: number
  }) => [...alarmKeys.lists(), params ?? {}] as const,
  details: () => [...alarmKeys.all, 'detail'] as const,
  detail: (id: string) => [...alarmKeys.details(), id] as const,
  counts: () => [...alarmKeys.all, 'counts'] as const,
  countsByFilter: (
    filters?: Pick<
      AlarmFilters,
      'nodeId' | 'role'
    >
  ) => [...alarmKeys.counts(), filters ?? {}] as const,
}
