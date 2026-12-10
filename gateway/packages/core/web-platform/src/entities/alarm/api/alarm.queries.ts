// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useQuery } from '@tanstack/react-query'
import {
  createListQuery,
  type ListQueryParams,
} from '../../../shared/lib/create-list-query'
import { z } from 'zod'
import type { AlarmType } from '../../../shared/api/generated/types.gen'
import { zAlarmDetail } from '../../../shared/api/generated/zod.gen'
import { alarmKeys } from './alarm.keys'

/**
 * Alarm lists poll on a fixed clock. The gateway filters, sorts and paginates
 * them, so the list is only ever what `GET /alarms` returns — the browser
 * never guesses which page a new alarm belongs on.
 */
const ALARM_LIST_POLL_MS = 5_000

// Rooted on the list family. `createListQuery` appends its own `'list'` segment, so the cached key
// is `['alarms', 'list', 'list', params]` — still under the `['alarms', 'list']`
// and `['alarms']` prefixes, which is all that refetching and invalidation match
// on.
/**
 * One row of the alarm list, whatever pack raised it. The generated enum is the
 * product-neutral spec's, and a pack adds alarm types it does not name (a
 * pack's site alarms, for instance), so the type is read as any string: one
 * pack's alarm must never fail the whole list. Every reader of the type
 * already falls back for one it has no words for.
 */
export const zAlarmListItem = zAlarmDetail.extend({
  type: z.string().transform(type => type as AlarmType),
})

const alarmQueries = createListQuery({
  queryKey: alarmKeys.lists(),
  endpoint: '/alarms',
  itemSchema: zAlarmListItem,
  refetchInterval: ALARM_LIST_POLL_MS,
})

export function useAlarmList(params: ListQueryParams) {
  return useQuery(alarmQueries.list(params))
}
