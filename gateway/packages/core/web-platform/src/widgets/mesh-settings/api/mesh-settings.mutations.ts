// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Mesh settings mutations: what a radio runs, and how its mesh is tuned
 * (through the app's mesh configuration API, `entities/mesh`, so the widget
 * saves the same way in every product's app); restarting a radio; and
 * zeroing the gateway's poll counters.
 */

import { useMutation, useQueryClient } from '@tanstack/react-query'

import { meshConfigKeys, useMeshConfigApi } from '../../../entities/mesh'
import { nodeKeys } from '../../../entities/node/api/node.keys'
import { mutateResource } from '../../../shared/lib/api-client'
import { dashboardKeys } from '../../../shared/lib/dashboard.keys'
import {
  zGatewayResetAllMeshStatsResponse,
  zRcpResetResponse,
} from '../../../shared/api/generated/zod.gen'
import type {
  MeshConfigUpdate,
  MeshTuningUpdate,
} from '../../../shared/api/generated/types.gen'

/**
 * What one radio runs, and with what settings.
 *
 * The gateway writes the radio's file and restarts its radio service; the
 * response's message says what happened, and the card shows it in place
 * rather than in a toast. A change that forms a new network is refused until
 * it is confirmed: the card asks, then sends it again with `confirmNewNetwork`.
 */
export function useUpdateMesh(radio: string) {
  const api = useMeshConfigApi()
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (body: MeshConfigUpdate) => api.putMesh(radio, body),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: meshConfigKeys.all })
    },
  })
}

/**
 * Read a Thread mesh's join string, once, when the owner asks.
 *
 * A mutation rather than a query on purpose: the string holds the network
 * key, so nothing caches it, refetches it or keeps it after the card lets
 * it go (`reset`). The gateway reads it from the radio on every call.
 */
export function useJoinString(radio: string) {
  const api = useMeshConfigApi()

  return useMutation({
    mutationFn: () => api.getJoinString(radio),
  })
}

/** How the gateway polls and advertises on one radio's mesh; a running mesh takes it at once. */
export function useUpdateMeshTuning(radio: string) {
  const api = useMeshConfigApi()
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (tuning: MeshTuningUpdate) => api.putTuning(radio, tuning),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: meshConfigKeys.all })
    },
  })
}

/**
 * Restart one radio's border router, which resets its RCP.
 *
 * On Wi-SUN every node re-authenticates and rejoins, which takes minutes; on
 * Thread the network resumes from its stored dataset. Never automatic: the
 * operator's call, behind a confirmation.
 */
export function useRestartRadio(radio: 'subghz' | '2p4ghz') {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: () =>
      mutateResource(
        `/gateway/meshes/${encodeURIComponent(radio)}/rcp/reset`,
        'POST',
        zRcpResetResponse,
        { mesh: radio, confirm: true }
      ),
    onSettled: () => {
      void queryClient.invalidateQueries({
        queryKey: dashboardKeys.gatewayStatus(),
      })
    },
  })
}

/**
 * Zero the gateway's own poll counters (polls, answers, missed polls) for
 * every device on every mesh. The radios and the devices keep theirs.
 */
export function useResetMeshStatistics() {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: () =>
      mutateResource(
        '/gateway/reset-all-mesh-stats',
        'POST',
        zGatewayResetAllMeshStatsResponse
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: nodeKeys.all })
    },
  })
}
