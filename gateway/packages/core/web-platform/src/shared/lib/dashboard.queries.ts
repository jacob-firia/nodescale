// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Dashboard Queries
 *
 * All useQuery hooks for the dashboard route.
 * Endpoint fetch functions are inlined rather than imported from a central location.
 * Promoted from routes/dashboard/data/ during FSD migration.
 */

import { useQuery } from '@tanstack/react-query'
import { fetchResource } from './api-client'
import { zCoreGatewayStatus } from '../api/generated/zod.gen'
import type { CoreGatewayStatus } from '../api/generated/types.gen'
import { dashboardKeys } from './dashboard.keys'

// ============================================================================
// Configuration
// ============================================================================

const GATEWAY_STATUS_POLL_MS = 10_000

// ============================================================================
// Fetch Functions (private)
// ============================================================================

async function fetchGatewayStatus(): Promise<CoreGatewayStatus> {
  return fetchResource('/gateway/status', zCoreGatewayStatus)
}

// ============================================================================
// Queries
// ============================================================================

/** Fetch gateway status (connectivity, uptime). Polls every 10s. */
export function useGatewayStatus(options: { enabled?: boolean } = {}) {
  const { enabled = true } = options
  return useQuery({
    queryKey: dashboardKeys.gatewayStatus(),
    queryFn: fetchGatewayStatus,
    enabled,
    refetchInterval: GATEWAY_STATUS_POLL_MS,
    staleTime: GATEWAY_STATUS_POLL_MS - 1000,
  })
}
