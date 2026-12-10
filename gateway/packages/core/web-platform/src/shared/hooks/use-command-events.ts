// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * useCommandEvents — polls GET /api/v1/commands/{id}/events while non-terminal.
 *
 * Returns DeviceEvents linked to one Command via request_id. Pair with
 * useCommandStatus and pass isTerminal to stop polling once the command
 * reaches a terminal state.
 */

import { useQuery } from '@tanstack/react-query'

import { zDeviceEventListResponse } from '../api/generated/zod.gen'
import { fetchResource } from '../lib/api-client'
import { commandKeys } from '../lib/command.keys'

const POLL_INTERVAL_MS = 2000

export function useCommandEvents({
  commandId,
  isTerminal = false,
  limit = 500,
  enabled = true,
}: {
  commandId: string | null
  isTerminal?: boolean
  limit?: number
  enabled?: boolean
}) {
  const query = useQuery({
    queryKey: commandKeys.events(commandId, limit),
    queryFn: () => {
      if (!commandId) throw new Error('commandId required')
      const params = new URLSearchParams({ limit: String(limit) })
      return fetchResource(
        `/commands/${encodeURIComponent(commandId)}/events?${params.toString()}`,
        zDeviceEventListResponse
      )
    },
    enabled: !!commandId && enabled,
    refetchInterval: isTerminal ? false : POLL_INTERVAL_MS,
    refetchIntervalInBackground: false,
    staleTime: POLL_INTERVAL_MS - 500,
  })

  return {
    ...query,
    events: query.data?.items ?? [],
    hasMore: query.data?.hasMore ?? false,
  }
}
