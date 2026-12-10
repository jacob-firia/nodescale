// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Re-read device state when a device confirms a write.
 *
 * A write is visible in two halves. The target, what the operator asked for,
 * is true the moment the gateway accepts the write, and the post-write refresh
 * shows it then. The reported half, what the device is actually doing, arrives
 * only with the device's echo, a poll or more later. Nothing else reads device
 * state at that moment, so without this every screen would wait out its own
 * poll clock: a device the operator just disabled would read "In service" for
 * up to ten seconds after it had stopped.
 *
 * The signal is the gateway's own sync judgment, which every write surface
 * already polls (`GET /nodes/{id}/properties/sync`, or the fleet form). A
 * property leaving the in-flight states, or a one-shot entry being dropped on
 * delivery, is the echo. One subscriber on the query cache watches every such
 * answer, so a new control that reads its sync status gets the refresh with no
 * code of its own.
 *
 * A device can echo faster than the browser reads. One hop from the gateway, a
 * mode write converges about 0.2 s after the gateway accepts it, so the first
 * sync answer after the write already says nothing is waiting, while the
 * write's own view-model read was served before the echo. No answer ever shows
 * the write waiting, so the first answer after a write that shows nothing
 * waiting counts as the echo too.
 */

import type { QueryClient } from '@tanstack/react-query'

import { refreshAfterEcho } from './post-write-refresh'
import { syncStatusKeys } from '../sync-status.keys'

/** The statuses in which the gateway is still waiting for the device. */
const IN_FLIGHT: ReadonlySet<string> = new Set(['pending', 'sent', 'offline'])

type PropertyBlocks = Record<string, Record<string, unknown> | null | undefined>

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function collect(properties: unknown, prefix: string, into: Set<string>): void {
  if (!isRecord(properties)) return
  for (const [featureSet, props] of Object.entries(
    properties as PropertyBlocks
  )) {
    if (!isRecord(props)) continue
    for (const [property, info] of Object.entries(props)) {
      const status = isRecord(info) ? info['syncStatus'] : undefined
      if (typeof status === 'string' && IN_FLIGHT.has(status)) {
        into.add(`${prefix}${featureSet}.${property}`)
      }
    }
  }
}

/**
 * Every property a sync answer says is still waiting for its device.
 *
 * Reads both shapes: one device's answer (`properties`) and the fleet answer
 * (`nodes`, each with its own `properties`). Anything else is nothing in
 * flight, so an unexpected payload can never trigger a refresh.
 */
export function inFlightPaths(data: unknown): Set<string> {
  const paths = new Set<string>()
  if (!isRecord(data)) return paths
  collect(data['properties'], '', paths)
  const nodes = data['nodes']
  if (isRecord(nodes)) {
    for (const [nodeId, node] of Object.entries(nodes)) {
      if (isRecord(node)) collect(node['properties'], `${nodeId}/`, paths)
    }
  }
  return paths
}

/** Whether any property that was waiting is no longer waiting. */
export function hasConverged(
  before: ReadonlySet<string>,
  after: ReadonlySet<string>
): boolean {
  for (const path of before) {
    if (!after.has(path)) return true
  }
  return false
}

/**
 * Watch every sync answer in the cache and refresh device state on an echo.
 *
 * Returns the unsubscribe function. Compares each answer with the previous one
 * for the same query, so the first answer a query sees never triggers a
 * refresh: nothing was waiting before it.
 */
export function subscribeRefreshOnEcho(queryClient: QueryClient): () => void {
  const previous = new Map<string, Set<string>>()
  // Successful writes so far, and the count each sync answer last saw: an
  // answer that sees a higher count is the first one after a write.
  let writes = 0
  const writesSeen = new Map<string, number>()

  const stopWrites = queryClient.getMutationCache().subscribe(event => {
    if (event.type === 'updated' && event.action.type === 'success') writes += 1
  })

  const stopAnswers = queryClient.getQueryCache().subscribe(event => {
    if (event.query.queryKey[0] !== syncStatusKeys.all[0]) return
    if (event.type === 'removed') {
      previous.delete(event.query.queryHash)
      writesSeen.delete(event.query.queryHash)
      return
    }
    if (event.type !== 'updated' || event.action.type !== 'success') return

    const after = inFlightPaths(event.query.state.data)
    const before = previous.get(event.query.queryHash)
    const firstAfterWrite =
      (writesSeen.get(event.query.queryHash) ?? writes) < writes
    previous.set(event.query.queryHash, after)
    writesSeen.set(event.query.queryHash, writes)
    if (!before) return
    if (hasConverged(before, after) || (firstAfterWrite && after.size === 0)) {
      refreshAfterEcho(queryClient)
    }
  })

  return () => {
    stopWrites()
    stopAnswers()
  }
}
