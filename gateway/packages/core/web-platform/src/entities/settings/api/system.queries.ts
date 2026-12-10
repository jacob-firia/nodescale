// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * System Query Hooks
 *
 * TanStack Query hooks for system version and update data.
 */
import { useQuery } from '@tanstack/react-query'

import { fetchResource } from '../../../shared/lib/api-client'
import { zSystemVersionResponse } from '../../../shared/api/generated/zod.gen'
import type { SystemVersionResponse } from '../../../shared/api/generated/types.gen'
import { systemKeys } from './system.keys'

// ============================================================================
// Fetch Functions (private)
// ============================================================================

async function fetchSystemVersion(): Promise<SystemVersionResponse> {
  return fetchResource('/system/version', zSystemVersionResponse)
}

// ============================================================================
// Queries
// ============================================================================

export function useSystemVersion() {
  return useQuery({
    queryKey: systemKeys.version(),
    queryFn: fetchSystemVersion,
    staleTime: 1000 * 60 * 5, // 5 minutes
  })
}
