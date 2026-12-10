// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The declarative grammar, for settings that persist.
 *
 * `useSyncStatus` is the imperative one and stays: a one-shot command is an
 * event, so watching it, confirming it and giving up on it is the right shape.
 * A persistent setting is not an event. It is a standing statement about how
 * the device should be configured, which rides every poll until the device
 * echoes it and does not expire, fail on a timer, or need watching. Driving it
 * with the one-shot lifecycle would stop the watcher after thirty seconds, drop
 * the cached snapshot, and silently put the field back to showing the device's
 * value with nothing on screen to say the write had not landed.
 *
 * So this hook has no start, no timeout, and no confirmation toast. It reads
 * the gateway's judgment for as long as its surface is mounted, and hands each
 * property back as a value to show and a marker to wear.
 *
 * There is no undo. The way back from a persistent setting is to set it
 * again: the control is always live and always shows the stored target, so
 * countermanding is the same act as writing in the first place.
 */

import { useCallback } from 'react'
import { useQuery } from '@tanstack/react-query'

import { zPropertySyncStatusResponse } from '../api/generated/zod.gen'
import { fetchResource } from '../lib/api-client'
import {
  deriveSyncDisplay,
  type SyncMarker,
} from '../lib/sync-status.derive'
import { syncStatusKeys } from '../lib/sync-status.keys'
import { inFlightPaths } from '../lib/query/refresh-on-echo'

/**
 * Matched to the mesh poll cadence rather than set as fast as it can go.
 *
 * The gateway's answer only changes when a device poll lands or a write is
 * accepted, and writes invalidate this query directly, so polling faster than
 * the mesh cannot surface anything sooner — it only costs a request per
 * device page per second.
 */
const POLL_INTERVAL_MS = 5_000

/**
 * While a write is waiting for an online device.
 *
 * This answer is how the page learns the device echoed the write, and the echo
 * is what re-reads the device's reported state (`refresh-on-echo`). At the
 * resting cadence an operator would wait up to five seconds after the device
 * took the change before seeing it. Two seconds is the cadence the gateway
 * declares for this route, the same the one-shot watcher uses.
 */
const PENDING_POLL_INTERVAL_MS = 2_000

/** Poll faster only while a write is waiting on a device that can answer it. */
export function nvSyncPollInterval(data: unknown): number {
  const online =
    typeof data === 'object' && data !== null && 'online' in data
      ? (data as { online: unknown }).online === true
      : false
  return online && inFlightPaths(data).size > 0
    ? PENDING_POLL_INTERVAL_MS
    : POLL_INTERVAL_MS
}

export interface NvPropertyState<T> {
  /**
   * What the device last told the gateway this property is. `undefined` when
   * the device has never reported it.
   *
   * This and `target` are the reported/target pair a surface needs to show for a
   * persistent value: two plain values that agree once the write lands. They
   * are read straight off the gateway's judgment, so every surface showing
   * this property shows the same two numbers.
   */
  readonly reported: T | undefined
  /**
   * What the gateway is trying to make the device — the operator's last write,
   * or the value the gateway captured at boot when nobody has written one.
   * `undefined` when the gateway holds no desired value at all.
   */
  readonly target: T | undefined
  /**
   * What the control should show: the operator's intent while it stands,
   * because a control that stops showing what was asked for has thrown away
   * the only record of it. `undefined` means the gateway has no opinion and
   * the surface should render its own data.
   */
  readonly displayValue: T | undefined
  /** Null when nobody has ever written this property — nothing to say. */
  readonly marker: SyncMarker<T> | null
}

export interface UseNvSyncParams {
  readonly nodeId: string | undefined
  /** Mount without polling — for a surface behind a collapsed section. */
  readonly enabled?: boolean
}

export interface UseNvSyncReturn {
  readonly get: <T = unknown>(
    featureSet: string,
    property: string
  ) => NvPropertyState<T>
}

const NO_PROPERTY: NvPropertyState<never> = {
  displayValue: undefined,
  reported: undefined,
  target: undefined,
  marker: null,
}

export function useNvSync({
  nodeId,
  enabled = true,
}: UseNvSyncParams): UseNvSyncReturn {

  const { data } = useQuery({
    queryKey: syncStatusKeys.detail(nodeId ?? ''),
    queryFn: () =>
      fetchResource(
        `/nodes/${nodeId}/properties/sync`,
        zPropertySyncStatusResponse
      ),
    enabled: enabled && !!nodeId,
    refetchInterval: query => nvSyncPollInterval(query.state.data),
    refetchIntervalInBackground: false,
  })

  const get = useCallback(
    <T = unknown>(featureSet: string, property: string): NvPropertyState<T> => {
      const block = data?.properties?.[featureSet]?.[property]
      if (!block) return NO_PROPERTY as NvPropertyState<T>

      const { displayValue, marker } = deriveSyncDisplay<T>(block, 'write')
      return {
        displayValue,
        // Straight off the judged block rather than out of `marker.transition`,
        // which the gateway drops once the two converge — a pair that vanished
        // when the write landed would be no pair at all.
        reported: (block.reported ?? undefined) as T | undefined,
        target: (block.desired ?? undefined) as T | undefined,
        marker,
      }
    },
    [data]
  )

  return { get }
}
