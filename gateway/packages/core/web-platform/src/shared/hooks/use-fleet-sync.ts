// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The same two facts, asked once for the whole fleet.
 *
 * `useNvSync` answers for one device, which is right on a device page and
 * wrong on a table of two hundred rows — mounting it per row would put two
 * hundred polls against two hundred URLs on one screen. This asks the fleet
 * endpoint instead: one request, every node, the same judged blocks, so the
 * rows derive their markers through the same primitive the device pages use.
 *
 * Read-only on purpose. There is no undo here. A fleet table is a read
 * surface: it shows that a row has not taken a change, and the way back
 * is on the device page that owns the write. Offering the verb per row would
 * put a two-hundred-row page one mis-click away from an unintended write.
 */

import { useCallback, useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'

import { zFleetPropertiesResponse } from '../api/generated/zod.gen'
import { fetchResource } from '../lib/api-client'
import {
  deriveSyncDisplay,
  type SyncMarker,
} from '../lib/sync-status.derive'
import { syncStatusKeys } from '../lib/sync-status.keys'
import type { SyncProperty } from './use-sync-status'

/** Matched to the mesh poll cadence, for the reason given in `use-nv-sync`. */
const POLL_INTERVAL_MS = 5_000

export interface UseFleetSyncParams {
  /**
   * Which properties to ask about. Sent as the endpoint's `fields` selection
   * rather than filtered client-side: a fleet answer carrying every property
   * of every node is most of the gateway's state, and a table needs two
   * columns of it.
   */
  readonly properties: readonly SyncProperty[]
  readonly enabled?: boolean
}

/**
 * What one node last reported for one property, and what the gateway is trying
 * to make it. Both `undefined` when the fleet answer has nothing for that node
 * and property at all.
 */
export interface FleetPropertyPair<T> {
  readonly reported: T | undefined
  readonly target: T | undefined
}

export interface UseFleetSyncReturn {
  /** Null when this node has never had this property written. */
  readonly get: <T = unknown>(
    nodeId: string,
    featureSet: string,
    property: string
  ) => SyncMarker<T> | null
  /**
   * The two plain values a fleet surface shows for a persistent property. Same
   * judged block `get` reads, without the state word, the age, or the undo
   * seed — a fleet table says which nodes report something other than the
   * target, and the device page says anything more than that.
   */
  readonly getPair: <T = unknown>(
    nodeId: string,
    featureSet: string,
    property: string
  ) => FleetPropertyPair<T>
}

const NO_PAIR: FleetPropertyPair<never> = {
  reported: undefined,
  target: undefined,
}

export function useFleetSync({
  properties,
  enabled = true,
}: UseFleetSyncParams): UseFleetSyncReturn {
  // Sorted so two callers asking for the same set in a different order share
  // one cache entry and one request, rather than polling the endpoint twice
  // for the same answer.
  const fields = useMemo(
    () =>
      properties
        .map(p => `${p.featureSet}.${p.property}`)
        .sort()
        .join(','),
    [properties]
  )

  const { data } = useQuery({
    queryKey: syncStatusKeys.fleet(fields),
    queryFn: () =>
      fetchResource(
        `/nodes/properties?fields=${encodeURIComponent(fields)}`,
        zFleetPropertiesResponse
      ),
    enabled: enabled && fields.length > 0,
    refetchInterval: POLL_INTERVAL_MS,
    refetchIntervalInBackground: false,
  })

  /**
   * One answer and the markers derived from it, kept together.
   *
   * `get` has to return the same object for the same question, or every caller
   * that passes the result as a prop breaks its own memoization — the site map
   * hands one to each of two hundred `React.memo`'d markers, so a zoom or a
   * filter would re-render all of them. Caching the derivations gives that.
   *
   * The cache is a field beside the answer it was derived from rather than a
   * map on its own, so the two cannot come apart: a new answer is a new cache,
   * and `get` reads both off the same object. Filled lazily because a fleet
   * answer covers every node while a screen usually asks about a handful.
   */
  const answer = useMemo(
    () => ({
      data,
      markers: new Map<string, SyncMarker<unknown> | null>(),
      pairs: new Map<string, FleetPropertyPair<unknown>>(),
    }),
    [data]
  )

  const get = useCallback(
    <T = unknown>(
      nodeId: string,
      featureSet: string,
      property: string
    ): SyncMarker<T> | null => {
      const key = `${nodeId}/${featureSet}.${property}`
      const cached = answer.markers.get(key)
      if (cached !== undefined) return cached as SyncMarker<T> | null

      const block = answer.data?.nodes?.[nodeId]?.properties?.[
        featureSet
      ]?.[property] as Parameters<typeof deriveSyncDisplay>[0] | undefined
      const marker = block ? deriveSyncDisplay<T>(block, 'write').marker : null
      answer.markers.set(key, marker as SyncMarker<unknown> | null)
      return marker
    },
    [answer]
  )

  const getPair = useCallback(
    <T = unknown>(
      nodeId: string,
      featureSet: string,
      property: string
    ): FleetPropertyPair<T> => {
      const key = `${nodeId}/${featureSet}.${property}`
      const cached = answer.pairs.get(key)
      if (cached !== undefined) return cached as FleetPropertyPair<T>

      const block =
        answer.data?.nodes?.[nodeId]?.properties?.[featureSet]?.[property]
      const pair: FleetPropertyPair<T> = block
        ? {
            reported: (block.reported ?? undefined) as T | undefined,
            target: (block.desired ?? undefined) as T | undefined,
          }
        : (NO_PAIR as FleetPropertyPair<T>)
      answer.pairs.set(key, pair as FleetPropertyPair<unknown>)
      return pair
    },
    [answer]
  )

  /**
   * The pair, held at one identity.
   *
   * `get` and `getPair` are each memoised, but a fresh wrapper object around
   * them undoes both for any caller that names the hook's result in a
   * dependency array — which is the ordinary way to use it. The site map does
   * exactly that, and the fresh identity travelled through a `useCallback`,
   * into a marker's popover contents, and into a map popup that re-measured
   * itself whenever its children changed. Re-measuring pans the map, and
   * panning renders the markers again: an unbounded loop that React ends by
   * tearing the map down with "maximum update depth exceeded".
   *
   * So the wrapper is memoised too. A hook whose parts are stable but whose
   * return value is not is a hook that only looks memoised.
   */
  return useMemo(() => ({ get, getPair }), [get, getPair])
}
