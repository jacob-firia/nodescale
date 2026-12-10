// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Topology query — fetches one mesh's graph while the mesh overlay is visible.
 */

import { useQuery } from '@tanstack/react-query'
import { fetchResource } from '../../../shared/lib/api-client'
import { zTopologyResponse } from '../../../shared/api/generated/zod.gen'
import { nodeKeys } from '../../../entities/node/api/node.keys'
import { TIMING } from '../model/site-map.constants'
import type { TopologyResponse } from '../model/site-map.topology.types'

/**
 * @param mesh The radio whose border router to draw; null: the gateway's first mesh.
 */
export function useSiteMapTopology(enabled: boolean, mesh: string | null) {
  return useQuery<TopologyResponse>({
    queryKey: [...nodeKeys.all, 'topology', mesh],
    queryFn: () =>
      fetchResource(
        mesh
          ? `/nodes/topology?mesh=${encodeURIComponent(mesh)}`
          : '/nodes/topology',
        zTopologyResponse
      ),
    refetchInterval: TIMING.TOPOLOGY_REFETCH_INTERVAL_MS,
    enabled,
  })
}
