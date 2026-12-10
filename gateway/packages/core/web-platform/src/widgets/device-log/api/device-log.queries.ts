// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * One device's log: the WARNING-and-above records the gateway reads from the
 * node's ring, through the app's `DeviceLogApi`.
 *
 *   GET  /nodes/{id}/log?limit=…       the stored records, newest first.
 *        Reading it also has the gateway check the node's log on every poll
 *        for the next minute, so the card polls it while it is on screen
 *        (10 s, the cadence the gateway's hot-route list declares) and keeps
 *        the node watched; a screen that is not showing it stops polling, and
 *        the gateway stops checking a minute later.
 *   POST /nodes/{id}/log/read?limit=…  polls the node now, reads what is
 *        new and answers with the same response, which replaces the cached one.
 *
 * A 503 means this gateway runs no node log at all: an answer, not a fault,
 * so it is neither retried nor polled again (the platform client counts each
 * 5xx toward the maintenance overlay, and a poll of one would trip it).
 */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import type { NodeLogResponse } from '../../../shared/api/generated/types.gen'
import { zNodeLogResponse } from '../../../shared/api/generated/zod.gen'
import { useRoleMayDo } from '../../../shared/lib/roles'
import { useDeviceLogApi } from './device-log-api'
import { deviceLogKeys } from './device-log.keys'

/** How often the card rereads the log while it is shown. */
export const DEVICE_LOG_POLL_MS = 10_000

/** Records the card asks for, newest first. */
export const DEVICE_LOG_LIMIT = 200

function statusOf(error: unknown): number | null {
  if (typeof error !== 'object' || error === null) return null
  const status = (error as { readonly status?: unknown }).status
  return typeof status === 'number' ? status : null
}

/** The gateway runs no node log (503), whichever client threw. */
export function isDeviceLogUnavailable(error: unknown): boolean {
  return statusOf(error) === 503
}

// The paths are written out where they are used, not built by a helper: the
// polled-route check (an app's `check:polled-routes`) reads the route a
// polling query hits from the literal in its queryFn.
export function useDeviceLog(nodeId: string) {
  const api = useDeviceLogApi()
  // Reading a node's log is an operator's: a viewer's request would only be refused.
  const mayRead = useRoleMayDo('GET /api/v1/nodes/{node_id}/log')
  return useQuery({
    queryKey: deviceLogKeys.detail(nodeId, DEVICE_LOG_LIMIT),
    queryFn: async (): Promise<NodeLogResponse> =>
      zNodeLogResponse.parse(
        await api.get(
          `/nodes/${encodeURIComponent(nodeId)}/log?limit=${DEVICE_LOG_LIMIT}`
        )
      ),
    enabled: nodeId !== '' && mayRead,
    refetchInterval: query =>
      isDeviceLogUnavailable(query.state.error) ? false : DEVICE_LOG_POLL_MS,
    retry: (failureCount, error) => {
      const status = statusOf(error)
      return status !== 503 && status !== 404 && failureCount < 1
    },
  })
}

/** "Read": poll the node for its log and show what came back. */
export function useReadDeviceLogNow(nodeId: string) {
  const api = useDeviceLogApi()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (): Promise<NodeLogResponse> =>
      zNodeLogResponse.parse(
        await api.post(
          `/nodes/${encodeURIComponent(nodeId)}/log/read?limit=${DEVICE_LOG_LIMIT}`
        )
      ),
    onSuccess: data =>
      queryClient.setQueryData(
        deviceLogKeys.detail(nodeId, DEVICE_LOG_LIMIT),
        data
      ),
  })
}
