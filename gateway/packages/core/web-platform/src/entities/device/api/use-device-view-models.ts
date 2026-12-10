// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * useDeviceViewModels — the canonical per-device view-model reads.
 *
 * Fetches the discriminated-union device VM list from GET /api/v1/devices/view-models
 * (paged to the full fleet) into the single converged cache `deviceKeys.viewModels()`.
 * Every consumer reads that one cache, and the optimistic mode write patches it:
 *   - `useDeviceViewModels()`      → the full union list
 *   - `selectDeviceById(list, id)` → one variant off that list
 *
 * A kind's projection over the same cache is the kind's own: a pack selects
 * its kind's subset and the per-id VM of that kind off these query options, so
 * those reads share this cache without this module naming a kind.
 */
import { useQuery } from '@tanstack/react-query'
import { z } from 'zod'

import { fetchList } from '../../../shared/lib/api-client'
import { activeDeviceViewModelUnion } from '@iot/web-platform'

import { deviceKeys } from './device.keys'

/** Poll cadence for the device view-model list. */
export const DEVICE_VIEW_MODEL_POLLING_INTERVAL = 10_000

/** Max page size GET /devices/view-models accepts (see node/device routes). */
const MAX_PAGE_SIZE = 200

/**
 * A device view-model variant, as GENERIC code sees one: a `kind` discriminant,
 * an `id`, and whatever else the kind that contributed it carries.
 *
 * Declaring the precise union here would mean composing it from each pack's
 * VM schemas plus the app's generic one, all imported by name. That would make
 * `@iot/web-platform` — the package whose whole purpose is to not know any
 * product's kinds — depend on every one of them.
 *
 * The open shape is not a loss of safety, it is where the safety belongs. Core
 * reads exactly two fields off a variant (`id`, to select one; `kind`, to route
 * it), and those are the two this declares. Every field beyond them belongs to
 * the kind that contributed the variant, and it is that kind's slot that narrows
 * to its own generated type — the same convention the component slots already
 * use for their `unknown` payloads.
 */
export interface DeviceViewModelUnion {
  readonly kind: string
  readonly id: string
  readonly [key: string]: unknown
}

/**
 * The parse shape for a fetch made with NO registry installed.
 *
 * Not-installed is a supported state (see `installActiveDeviceRegistry`), and a
 * fetch is not the place to discover that a shell forgot to compose. So core
 * validates the two fields it reads itself and passes the rest through
 * untouched: a device still parses, `selectDeviceById` still finds it, and the
 * kind slots that would have narrowed the remainder are absent anyway.
 */
const zUncomposedDeviceViewModel = z
  .object({ kind: z.string(), id: z.string() })
  .passthrough()

/**
 * The schema one device view model is validated against, resolved AT CALL TIME
 * from the shell's registry rather than at module evaluation. The list read and
 * a pack's single-device read both use it.
 *
 * Lazy on purpose: this module is imported by widgets, and a widget import can
 * be evaluated before the shell's registry module has run. Reading the union per
 * fetch costs one map walk and removes the boot-order assumption entirely.
 */
export function deviceViewModelSchema() {
  return (activeDeviceViewModelUnion() ??
    zUncomposedDeviceViewModel) as z.ZodType<DeviceViewModelUnion>
}

/**
 * Fetch the entire device-VM fleet, following pagination. The endpoint caps pageSize
 * at 200; for fleets larger than one page we walk subsequent pages so the cache always
 * holds the COMPLETE fleet — every consumer expects the full list, so a page-1-only
 * fetch would silently truncate.
 *
 * Pass the query's `signal`. A write refreshes this list twice in quick
 * succession and TanStack cancels the first; only a request that carries the
 * signal is actually aborted, so without it a large site downloaded every
 * page twice per write. The walk also stops between pages once the
 * signal fires.
 */
export async function fetchAllDeviceViewModels({
  signal,
}: { signal?: AbortSignal } = {}): Promise<DeviceViewModelUnion[]> {
  const schema = deviceViewModelSchema()
  const first = await fetchList(
    `/devices/view-models?pageSize=${MAX_PAGE_SIZE}`,
    schema,
    { signal }
  )
  const items: DeviceViewModelUnion[] = [...first.items]
  let page = first.page
  let hasMore = first.hasMore
  while (hasMore) {
    signal?.throwIfAborted()
    page += 1
    const next = await fetchList(
      `/devices/view-models?pageSize=${MAX_PAGE_SIZE}&page=${page}`,
      schema,
      { signal }
    )
    items.push(...next.items)
    hasMore = next.hasMore
  }
  return items
}

/**
 * Shared query options for the one converged device-VM list cache.
 *
 * Every poll returns the whole fleet, and almost all of it is unchanged from
 * the last one. TanStack's default structural sharing hands each unchanged
 * device its previous object back, so the rows, map markers and selectors for
 * devices that did not move keep their identity and do not re-render — at
 * field fleet sizes that is the difference between re-rendering one row per
 * poll and re-rendering all of them.
 *
 * `staleTime` sits just under the poll so a remount between polls (opening a
 * device page from the table) reuses the list rather than walking the fleet
 * again. A write still refetches it at once: invalidation ignores the window.
 */
export function deviceViewModelsQueryOptions(
  refetchInterval: number | false = false
) {
  return {
    queryKey: deviceKeys.viewModels(),
    queryFn: ({ signal }: { signal: AbortSignal }) =>
      fetchAllDeviceViewModels({ signal }),
    staleTime: DEVICE_VIEW_MODEL_POLLING_INTERVAL - 1000,
    refetchInterval,
  }
}

/** The full discriminated-union device VM list (all device kinds). */
export function useDeviceViewModels() {
  return useQuery(
    deviceViewModelsQueryOptions(DEVICE_VIEW_MODEL_POLLING_INTERVAL)
  )
}

/**
 * Find a single device variant by id. The device VM's `id` is the node id, and every
 * caller passes that id (the device-detail route is node-keyed), so an exact match is
 * the only path.
 */
export function selectDeviceById(
  list: DeviceViewModelUnion[],
  id: string | undefined
): DeviceViewModelUnion | undefined {
  if (id == null) return undefined
  return list.find(vm => vm.id === id)
}
