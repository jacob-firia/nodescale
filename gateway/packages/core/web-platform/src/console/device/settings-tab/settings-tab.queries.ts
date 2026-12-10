// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Data hooks for the device Settings tab (and the commissioning box that
 * still reads them).
 *
 *   - GET   /v1/commissioning/{id}/checklist   what the node still needs; polled
 *     while it is incomplete, since a written setting turns done only once
 *     the node reports it back
 *   - PUT   /v1/nodes/{id}/name             rename the node
 *   - PUT   /v1/nodes/{id}/properties       set its location
 *   - PATCH /v1/nodes/{id}/commissioned     put it in or out of service
 *
 * The settings themselves are written through the Properties tab's own hooks
 * (`usePropertyEdit`), so a setting edits the same way in both places.
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { nodePositionWrite } from '../../../entities/node'

import { fetchResource, mutateResource } from '../../../shared/lib'
import {
  zNodeChecklistResponse,
  zNodeCommissionedResponse,
  zNodePropertiesUpdateResponse,
  zNodeRenameResponse,
} from '../../../shared/api/generated/zod.gen'
import type { NodeChecklistResponse } from '../../../shared/api/generated/types.gen'
import { deviceKeys } from '../../../entities/device/api/device.keys'

/** Checklist poll while incomplete: a setting is done when the node echoes it. */
const CHECKLIST_POLL_MS = 5_000

export const checklistKey = (id: string) =>
  ['commissioning', id, 'checklist'] as const

function nodePath(id: string): string {
  return `/nodes/${encodeURIComponent(id)}`
}

export function useChecklist(id: string) {
  return useQuery({
    queryKey: checklistKey(id),
    queryFn: async (): Promise<NodeChecklistResponse> =>
      (await fetchResource(
        `/commissioning/${encodeURIComponent(id)}/checklist`,
        zNodeChecklistResponse
      )) as NodeChecklistResponse,
    enabled: id !== '',
    refetchInterval: query =>
      query.state.data?.complete ? false : CHECKLIST_POLL_MS,
  })
}

/**
 * Re-read the checklist at once, after a setting is written: its item turns
 * "waiting for the node" now, not at the next poll.
 */
export function useRefreshChecklist(id: string) {
  const queryClient = useQueryClient()
  return () => void queryClient.invalidateQueries({ queryKey: checklistKey(id) })
}

/** Re-read what a commissioning write changes: the checklist and the device. */
function useRefreshAfterWrite(id: string) {
  const queryClient = useQueryClient()
  return () => {
    void queryClient.invalidateQueries({ queryKey: checklistKey(id) })
    void queryClient.invalidateQueries({ queryKey: deviceKeys.viewModel(id) })
  }
}

export function useRenameNode(id: string) {
  const refresh = useRefreshAfterWrite(id)
  return useMutation({
    mutationFn: (name: string) =>
      mutateResource(
        `${nodePath(id)}/name`,
        'PUT',
        zNodeRenameResponse,
        { name }
      ),
    onSuccess: refresh,
  })
}

export function useSetLocation(id: string) {
  const refresh = useRefreshAfterWrite(id)
  return useMutation({
    mutationFn: ({ lat, lng }: { lat: number; lng: number }) =>
      mutateResource(
        `${nodePath(id)}/properties`,
        'PUT',
        zNodePropertiesUpdateResponse,
        {
          properties: nodePositionWrite(lat, lng),
          sourceKind: 'operator',
          sourceSubsystem: 'operator.device_control',
        }
      ),
    onSuccess: refresh,
  })
}

export function useSetInService(id: string) {
  const refresh = useRefreshAfterWrite(id)
  return useMutation({
    mutationFn: (inService: boolean) =>
      mutateResource(
        `${nodePath(id)}/commissioned`,
        'PATCH',
        zNodeCommissionedResponse,
        {
          isCommissioned: inService,
          reason: 'Set from the commissioning box',
        }
      ),
    onSuccess: refresh,
  })
}
