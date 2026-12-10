// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The gateway's two setup routes, through this package's API client: whether
 * the gateway has an owner, and the claim that creates or recovers one.
 * Both answer without a session.
 */

import { useQuery } from '@tanstack/react-query'

import { fetchResource, mutateResource } from '../../../shared/lib/api-client'
import {
  zSetupClaimResponse,
  zSetupStatusResponse,
} from '../../../shared/api/generated/zod.gen'
import type { ClaimGatewayValues } from '../ui/claim-gateway-form'

export const setupStatusKey = ['gateway', 'setup', 'status'] as const

/** Whether the gateway has an owner yet, and whether a recovery code waits. */
export function useSetupStatus() {
  return useQuery({
    queryKey: setupStatusKey,
    queryFn: () => fetchResource('/setup/status', zSetupStatusResponse),
    // The sign-in form is the fallback, so a gateway that cannot say is
    // treated as claimed rather than retried.
    retry: false,
    staleTime: 30_000,
  })
}

/** Claim the gateway with its setup code; the gateway sets the session cookie. */
export async function claimGateway(values: ClaimGatewayValues) {
  return mutateResource('/setup/claim', 'POST', zSetupClaimResponse, values)
}
