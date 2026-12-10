// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Settings Query Hooks
 *
 * TanStack Query hooks for settings data fetching.
 */

import { useQuery } from '@tanstack/react-query'

import { fetchResource } from '../../../shared/lib/api-client'
import { zCoreGatewaySettingsResponse } from '../../../shared/api/generated/zod.gen'
import type { CoreGatewaySettingsResponse } from '../../../shared/api/generated/types.gen'
import { gatewayKeys } from './settings.keys'

// ============================================================================
// Fetch Functions (private)
// ============================================================================

async function fetchGatewaySettings(): Promise<CoreGatewaySettingsResponse> {
  return fetchResource('/gateway/settings', zCoreGatewaySettingsResponse)
}

// ============================================================================
// Queries
// ============================================================================

/**
 * Query hook for gateway settings.
 *
 * Fetches gateway settings including location, timezone and display units.
 * SettingsBootstrap (entities/settings, mounted by each app's router) reads the result and
 * initializes the module-level site timezone and display units.
 */
export function useGatewaySettings() {
  return useQuery({
    queryKey: gatewayKeys.settings(),
    queryFn: fetchGatewaySettings,
    staleTime: 1000 * 60 * 5, // 5 minutes
  })
}
