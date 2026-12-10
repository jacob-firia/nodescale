// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Site-map data queries.
 *
 * All useQuery calls for site-map live here (architecture rule: queries in data/).
 */

import { useQuery } from '@tanstack/react-query'
import { fetchList } from '../../../shared/lib/api-client'
import { zServedNodeSummary } from '../../../shared/api/served-schemas'
import {
  ALL_NODES_PAGE_SIZE,
  nodeKeys,
} from '../../../entities/node/api/node.keys'
import type { QueryLike } from '@iot/ui/shared/lib/match-query-status'
import { TIMING } from '../model/site-map.constants'
import type { NodeSummaryDomainEntry } from '../../../entities/node/model/node-summary.types'

/**
 * Return shape of useSiteMapNodes.
 *
 * Widened to include QueryLike fields — additive, non-breaking.
 * Non-migrated consumers that read only `nodes` continue to compile.
 * The `TData` param is `unknown` because consumers access site-map data
 * via the `nodes` derived field, not via raw `data`.
 */
export type NodesQueryResult = QueryLike<unknown, Error> & {
  readonly nodes: ReadonlyArray<NodeSummaryDomainEntry>
}

export function useSiteMapNodes(): NodesQueryResult {
  const query = useQuery({
    queryKey: nodeKeys.allOnOnePage(),
    queryFn: () =>
      fetchList(
        `/nodes?pageSize=${ALL_NODES_PAGE_SIZE}`,
        zServedNodeSummary
      ),
    refetchInterval: TIMING.NODE_REFETCH_INTERVAL_MS,
    staleTime: TIMING.NODE_REFETCH_INTERVAL_MS - 500,
  })

  // The wire payload (zServedNodeSummary) carries every domain field
  // structurally — the parsed items array from TanStack Query is itself stable
  // between fetches, so we hand it straight through (React.memo on each
  // NodeMarker and the downstream useMemos in useSiteMapPageData rely on
  // that reference stability). No per-item mapping is needed.
  const nodes = (query.data?.items ??
    []) as ReadonlyArray<NodeSummaryDomainEntry>
  return { ...query, nodes }
}
