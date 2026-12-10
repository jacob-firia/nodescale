// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * useCommandStatus — polls GET /api/v1/commands/{id} while non-terminal.
 *
 * Provides a cancel() mutation that calls DELETE /api/v1/commands/{id}
 * and invalidates the query on success.
 */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { z } from 'zod'

import {
  zCommandCancelResponse,
  zCommandResponse,
} from '../api/generated/zod.gen'
import { fetchResource, mutateResource } from '../lib/api-client'
import { commandKeys } from '../lib/command.keys'

export type Command = z.output<typeof zCommandResponse>
export type CancelResult = z.output<typeof zCommandCancelResponse>

const TERMINAL_STATUSES = new Set([
  'completed',
  'partial',
  'failed',
  'cancelled',
])
const POLL_INTERVAL_MS = 2000

export function useCommandStatus({
  commandId,
  enabled = true,
  onError,
}: {
  commandId: string | null
  enabled?: boolean
  onError?: (error: Error) => void
}) {
  const queryClient = useQueryClient()

  const query = useQuery({
    queryKey: commandKeys.detail(commandId),
    queryFn: async () => {
      if (!commandId) throw new Error('commandId required')
      return fetchResource(
        `/commands/${encodeURIComponent(commandId)}`,
        zCommandResponse
      )
    },
    enabled: !!commandId && enabled,
    refetchInterval: q => {
      const data = q.state.data
      if (!data) return POLL_INTERVAL_MS
      return TERMINAL_STATUSES.has(data.status) ? false : POLL_INTERVAL_MS
    },
    refetchIntervalInBackground: false,
    staleTime: POLL_INTERVAL_MS - 500,
  })

  const cancelMutation = useMutation({
    mutationFn: async () => {
      if (!commandId) throw new Error('commandId required')
      return mutateResource(
        `/commands/${encodeURIComponent(commandId)}`,
        'DELETE',
        zCommandCancelResponse
      )
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: commandKeys.detail(commandId),
      })
    },
    onError: (err: Error) => {
      onError?.(err)
    },
  })

  return {
    ...query,
    command: query.data,
    isTerminal: query.data ? TERMINAL_STATUSES.has(query.data.status) : false,
    cancel: cancelMutation.mutateAsync,
    isCancelling: cancelMutation.isPending,
    cancelError: cancelMutation.error,
  }
}
