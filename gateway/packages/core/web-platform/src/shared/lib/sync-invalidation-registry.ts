// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Sync-invalidation registry.
 *
 * `useSyncStatus` is generic property-sync machinery: on a confirmed or
 * cancelled write it invalidates the core node detail cache, plus any
 * kind-specific properties cache a pack cares about. Rather than hard-import a
 * pack's entity query keys, it invalidates every factory a pack registers
 * here, so `shared/hooks/use-sync-status` names no pack entity. A pack
 * registers its properties-cache key factory at the app's pack-composition
 * root.
 *
 * Invalidating a factory whose query has no cached data is a no-op, so a pack's
 * factory can run for every sync without effect until its surface is mounted,
 * and invalidates on every sync once the pack is registered.
 */
import type { QueryKey } from '@tanstack/react-query'

/** A pack-registered query-key factory keyed on the synced node id. */
export type SyncInvalidationKey = (nodeId: string) => QueryKey

const factories: SyncInvalidationKey[] = []

/** Register a pack's properties-cache key factory (called at composition). */
export function registerSyncInvalidationKey(
  factory: SyncInvalidationKey
): void {
  factories.push(factory)
}

/** The registered query keys to invalidate for a synced node. */
export function getSyncInvalidationKeys(nodeId: string): QueryKey[] {
  return factories.map(factory => factory(nodeId))
}
