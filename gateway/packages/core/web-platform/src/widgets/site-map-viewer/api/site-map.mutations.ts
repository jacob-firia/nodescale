// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Site-map data mutations.
 *
 * All useMutation calls for site-map live here (architecture rule: mutations in data/).
 */

import { useCallback, useRef } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'

import { mutateResource } from '../../../shared/lib/api-client'
import {
  zGatewayLocationUpdateResponse,
  zNodePropertiesUpdateResponse,
} from '../../../shared/api/generated/zod.gen'
import type {
  CoreGatewaySettingsResponse,
  NodePropertiesUpdateResponse,
} from '../../../shared/api/generated/types.gen'
import { nodeKeys } from '../../../entities/node/api/node.keys'
import { gatewayKeys } from '../../../entities/settings/api/settings.keys'
import { dashboardKeys } from '../../../shared/lib/dashboard.keys'
import type { NodeSummaryDomainEntry as NodeSummary } from '../../../entities/node/model/node-summary.types'
import { showSuccessToast, showErrorToast } from '../../../shared/lib/toast'
import {
  assertPropertyWriteAccepted,
  isWriteRefusal,
} from '../../../shared/lib/property-write-result'
import { useSiteMapStore } from './site-map.store'
import { buildNodePositionProperties } from '../../../entities/node/lib/node-position'
import { NODE_SET } from '../../../shared/config'

type PositionMutationData = {
  readonly nodeId: string
  readonly lat: number
  readonly lng: number
}

/**
 * Where one node's marker sat before the drag.
 *
 * `lat`/`lng` are nullable because an uncommissioned row has no position yet
 * — restoring `null` puts that row back to unplaced, which is correct.
 */
type PreviousPosition = {
  readonly nodeId: string
  readonly lat: number | null
  readonly lng: number | null
}

/** Write one node's coordinates into every cached fleet list. */
function patchCachedPosition(
  queryClient: ReturnType<typeof useQueryClient>,
  nodeId: string,
  lat: number | null,
  lng: number | null
): void {
  queryClient.setQueriesData(
    { queryKey: nodeKeys.lists() },
    (old: { items: NodeSummary[]; total: number } | undefined) => {
      if (!old) return old
      return {
        ...old,
        items: old.items.map(wp =>
          wp.id === nodeId ? { ...wp, lat, lng } : wp
        ),
      }
    }
  )
}

/** This node's coordinates as any cached fleet list currently holds them. */
function readCachedPosition(
  queryClient: ReturnType<typeof useQueryClient>,
  nodeId: string
): PreviousPosition {
  for (const [, data] of queryClient.getQueriesData({
    queryKey: nodeKeys.lists(),
  })) {
    const items = (data as { items?: NodeSummary[] } | undefined)?.items
    const row = items?.find(wp => wp.id === nodeId)
    if (row) return { nodeId, lat: row.lat ?? null, lng: row.lng ?? null }
  }
  return { nodeId, lat: null, lng: null }
}

/**
 * True when a position write was queued for an *offline* device. node.lat/lon
 * are RW_NV, so an offline write persists to nv_config and is delivered on
 * reconnect — the map already shows the new position, but the toast should say
 * "queued" rather than "updated" since the device hasn't applied it yet.
 *
 * The top-level response status is "queued" for both online and offline writes,
 * so the distinguishing signal is the per-property syncStatus: "offline" when
 * queued for reconnect, "pending" when the online device will sync momentarily.
 */
function isQueuedForReconnect(
  response: NodePropertiesUpdateResponse
): boolean {
  const syncStates = response.syncStates
  if (!syncStates) return false
  for (const featureSetStates of Object.values(syncStates)) {
    for (const state of Object.values(featureSetStates)) {
      if ((state as { syncStatus?: string }).syncStatus === 'offline') {
        return true
      }
    }
  }
  return false
}

/**
 * Handles the full node position update flow:
 * optimistic cache update → clear repositioning state → API call → rollback on error.
 *
 * Returns `handleConfirm` (the full confirm action) and `isPending` for loading state.
 */
export function useUpdateNodePosition() {
  const queryClient = useQueryClient()
  const confirmRepositioning = useSiteMapStore(s => s.confirmRepositioning)
  const previousPositionRef = useRef<PreviousPosition | null>(null)

  const mutation = useMutation({
    mutationFn: async (data: PositionMutationData) => {
      // Position is written through the property path.
      // buildNodePositionProperties converts decimal
      // degrees → decimicrodegrees and emits the `lon` key (not `lng`).
      // node.lat/lon are RW_NV, so an offline or not-yet-registered device
      // QUEUES server-side and the write is delivered on reconnect.
      const response = await mutateResource(
        `/nodes/${data.nodeId}/properties`,
        'PUT',
        zNodePropertiesUpdateResponse,
        {
          properties: {
            [NODE_SET]: buildNodePositionProperties(data.lat, data.lng),
          },
          sourceKind: 'operator',
          sourceSubsystem: 'operator.site_map',
        }
      )
      // Rejections arrive as status='failed'/'invalid' inside an HTTP 200 —
      // throw so onError rolls back the optimistic patch instead of the
      // marker silently snapping back on the post-success refetch.
      //
      // For *this* payload the in-band rejection is currently unreachable:
      // node.lat/lon are RW_NV, so an offline or unregistered device queues
      // rather than refusing, and a bad coordinate comes back as an HTTP 422.
      // The check stays because the guarantee is about the payload, not the
      // route — adding one non-RW_NV property here would make it live again,
      // and removing it now means nobody notices when that happens.
      assertPropertyWriteAccepted(response)
      return response
    },
    meta: { skipToast: true },
    onMutate: async () => {
      // Cancel outgoing refetches to avoid overwriting the optimistic update
      await queryClient.cancelQueries({ queryKey: nodeKeys.all })
    },
    onSuccess: response => {
      previousPositionRef.current = null
      queryClient.invalidateQueries({ queryKey: nodeKeys.all })
      showSuccessToast(
        isQueuedForReconnect(response)
          ? 'Position queued — applies when the device reconnects'
          : 'Position updated'
      )
    },
    onError: (err: unknown) => {
      const previous = previousPositionRef.current
      previousPositionRef.current = null

      // Only move the marker back when the gateway actually said it did not
      // store the position. A 5xx or a dropped connection means we never got
      // an answer, and the write commits server-side before the response is
      // built — so putting the pin back there would undo a change that very
      // likely took effect, with nothing on screen to say so.
      if (isWriteRefusal(err)) {
        if (previous) {
          patchCachedPosition(
            queryClient,
            previous.nodeId,
            previous.lat,
            previous.lng
          )
        }
        // No errorMessage override: the thrown error carries the gateway's
        // own reason (e.g. "Not delivered — device is offline"), which beats
        // a generic "Failed to update position".
        showErrorToast(err)
        return
      }

      // Deliberately not "failed": we do not know that it did. The marker
      // stays where the operator put it, and the one honest instruction is
      // how to find out what actually happened.
      showErrorToast(err, {
        errorMessage:
          "Couldn't confirm the new position — reload to see what the gateway has",
      })
    },
  })

  // Destructured because the mutation object itself is not referentially
  // stable, so depending on it would rebuild handleConfirm on every render.
  // `mutate` is stable.
  const { mutate, isPending } = mutation

  const handleConfirm = useCallback(async () => {
    const { repositioning } = useSiteMapStore.getState()
    if (
      !repositioning.isActive ||
      !repositioning.nodeId ||
      !repositioning.currentDragPosition
    ) {
      return
    }

    const data: PositionMutationData = {
      nodeId: repositioning.nodeId,
      lat: repositioning.currentDragPosition.lat,
      lng: repositioning.currentDragPosition.lng,
    }

    // 1. Remember only this node's two coordinates.
    //
    // Snapshotting every query under `nodeKeys.lists()` and replaying the
    // whole objects would work, but that prefix is shared with the assets
    // table, mesh trends, the commissioning map and the device-selection step,
    // and those lists keep refetching underneath us. A rollback would then
    // throw away up to half a minute of unrelated fleet telemetry across four
    // surfaces because one coordinate was refused. Per-row and per-field, the
    // revert is also idempotent and order-independent, so a stale snapshot
    // cannot exist.
    previousPositionRef.current = readCachedPosition(
      queryClient,
      data.nodeId
    )

    // 2. Update cache synchronously - marker will use new position
    patchCachedPosition(queryClient, data.nodeId, data.lat, data.lng)

    // 3. Clear repositioning state - the marker reads from the updated cache
    confirmRepositioning()

    // 4. Send mutation to server.
    //
    // `mutate`, not `mutateAsync`: this runs from an onClick handler that
    // discards the returned promise, so with `mutateAsync` every failure would
    // surface as an uncaught rejection in the console. `mutate` reports through onError
    // instead, and nothing downstream reads the result.
    mutate(data)
  }, [confirmRepositioning, mutate, queryClient])

  return { handleConfirm, isPending }
}

/**
 * Moves the gateway: the dragged position becomes the site's location (the
 * gateway settings' `gatewayLat`/`gatewayLng`, the same write as the location
 * in Site Settings).
 *
 * The marker stays where it was dropped while the write runs: the settings
 * cache takes the new position at once, and the map's gateway sync follows it.
 * Any failure re-reads the settings, so the marker shows what the gateway
 * actually holds.
 */
export function useUpdateGatewayPosition() {
  const queryClient = useQueryClient()
  const cancelRepositioning = useSiteMapStore(s => s.cancelRepositioning)

  const { mutate, isPending } = useMutation({
    mutationFn: (position: { lat: number; lng: number }) =>
      mutateResource(
        '/gateway/location',
        'PUT',
        zGatewayLocationUpdateResponse,
        { gatewayLat: position.lat, gatewayLng: position.lng }
      ),
    meta: { skipToast: true },
    onMutate: async position => {
      await queryClient.cancelQueries({ queryKey: gatewayKeys.settings() })
      queryClient.setQueryData<CoreGatewaySettingsResponse>(
        gatewayKeys.settings(),
        old =>
          old && {
            ...old,
            gatewayLat: position.lat,
            gatewayLng: position.lng,
            locationSet: true,
          }
      )
    },
    onSuccess: () => {
      showSuccessToast('Gateway position updated')
    },
    // The gateway's own reason (an out-of-range coordinate) says more than
    // a generic message would.
    onError: (err: unknown) => showErrorToast(err),
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: gatewayKeys.settings() })
      queryClient.invalidateQueries({
        queryKey: dashboardKeys.gatewayStatus(),
      })
    },
  })

  const handleConfirm = useCallback(() => {
    const { repositioning, moveGateway } = useSiteMapStore.getState()
    if (
      !repositioning.isActive ||
      repositioning.target !== 'gateway' ||
      !repositioning.currentDragPosition
    ) {
      return
    }
    const position = repositioning.currentDragPosition
    moveGateway(position)
    cancelRepositioning()
    mutate(position)
  }, [cancelRepositioning, mutate])

  return { handleConfirm, isPending }
}
