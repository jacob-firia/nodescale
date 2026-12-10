// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useQuery } from '@tanstack/react-query'
import {
  createListQuery,
  type ListQueryParams,
} from '../../../shared/lib/create-list-query'
import { zServedNodeSummary } from '../../../shared/api/served-schemas'

/**
 * The node roster, as a `useDataTable`-shaped list query.
 *
 * Distinct from `useNodes` in this same folder, which hits the same
 * endpoint with the same schema but builds its key through `nodeKeys` and
 * does not poll by default. The two are near-duplicates that should converge,
 * but their query keys differ, so a naive merge would silently repoint every
 * caller's cache entry, which is a behaviour change.
 */
/**
 * Poll cadence for the node summary list.
 *
 * A fleet's worth of summaries is the most expensive list the dashboard reads,
 * so the list polls only while it is mounted, and a write anywhere in the app
 * refreshes it at once through the shared post-write refresh.
 */
export const NODE_LIST_POLL_MS = 5_000

const nodeQueries = createListQuery({
  queryKey: ['nodes'],
  endpoint: '/nodes',
  itemSchema: zServedNodeSummary,
  refetchInterval: NODE_LIST_POLL_MS,
})

/**
 * The list's query options. Fresh for one poll on purpose: a write
 * invalidates the list whatever the window says, so the window's only job is
 * to stop a remount or a refocused tab from refetching data younger than one
 * poll.
 */
export function nodeListQueryOptions(params: ListQueryParams) {
  return nodeQueries.list(params, { staleTime: NODE_LIST_POLL_MS })
}

export function useNodeList(params: ListQueryParams) {
  return useQuery(nodeListQueryOptions(params))
}
