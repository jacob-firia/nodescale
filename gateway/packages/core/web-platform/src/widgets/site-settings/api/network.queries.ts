// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Host Network Query Hooks
 *
 * TanStack Query hooks for host networking and clock-sync state.
 */
import { useQuery } from '@tanstack/react-query'

import { fetchResource } from '../../../shared/lib/api-client'
import { zHostNetworkInfo } from '@iot/web-platform/shared/api/generated/zod.gen'
import type { HostNetworkInfo } from '@iot/web-platform/shared/api/generated/types.gen'
import { networkKeys } from './network.keys'

// ============================================================================
// Fetch Functions (private)
// ============================================================================

async function fetchHostNetwork(): Promise<HostNetworkInfo> {
  return fetchResource('/system/network', zHostNetworkInfo)
}

// ============================================================================
// Queries
// ============================================================================

export function useHostNetwork() {
  return useQuery({
    queryKey: networkKeys.host(),
    queryFn: fetchHostNetwork,
    // Clock offset and link state are live values an operator watches while
    // diagnosing, so keep them fresh while the panel is open.
    staleTime: 1000 * 15,
    refetchInterval: 1000 * 30,
  })
}
