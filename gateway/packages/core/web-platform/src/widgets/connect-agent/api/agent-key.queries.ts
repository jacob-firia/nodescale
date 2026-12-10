// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A person's own agent key. Reading it never returns the key itself: the
 * gateway keeps only a record of it, so the key appears once, in the answer to
 * making it, and the page holds it in memory until the person is done with it.
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import {
  zAgentKeyTurnedOff,
  zMyAgentKey,
  zNewAgentKey,
} from '../../../shared/api/generated/zod.gen'
import type { MakeAgentKeyRequest } from '../../../shared/api/generated/types.gen'
import { fetchResource, mutateResource } from '../../../shared/lib/api-client'
import { ApiError } from '../../../shared/lib/api-errors'

export const agentKeyKeys = {
  all: ['my-agent-key'] as const,
  mine: () => [...agentKeyKeys.all, 'mine'] as const,
}

/** Your agent key's record (state, cap, dates), or null when you have none. */
export function useMyAgentKey() {
  return useQuery({
    queryKey: agentKeyKeys.mine(),
    queryFn: () => fetchResource('/me/agent-key', zMyAgentKey.nullable()),
  })
}

/** Make your agent key; the answer carries the key, this once. */
export function useMakeAgentKey() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: MakeAgentKeyRequest) =>
      mutateResource('/me/agent-key', 'POST', zNewAgentKey, body),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: agentKeyKeys.all })
    },
  })
}

/**
 * After a refusal because the key changed elsewhere (409), read it again, so
 * the page shows the key as it is now.
 */
function rereadOnConflict(
  queryClient: ReturnType<typeof useQueryClient>
): (error: unknown) => void {
  return error => {
    if (error instanceof ApiError && error.status === 409) {
      void queryClient.invalidateQueries({ queryKey: agentKeyKeys.all })
    }
  }
}

/**
 * Replace your agent key with a new one at the same cap. It names the key the
 * page showed (`jti`), so a key changed in another tab is never replaced blind.
 */
export function useRotateAgentKey() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (jti: string) =>
      mutateResource('/me/agent-key/rotate', 'POST', zNewAgentKey, { jti }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: agentKeyKeys.all })
    },
    onError: rereadOnConflict(queryClient),
  })
}

/** Turn off your agent key, the one the page showed; its sessions end now. */
export function useTurnOffAgentKey() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (jti: string) =>
      mutateResource(
        `/me/agent-key?${new URLSearchParams({ jti }).toString()}`,
        'DELETE',
        zAgentKeyTurnedOff
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: agentKeyKeys.all })
    },
    onError: rereadOnConflict(queryClient),
  })
}
