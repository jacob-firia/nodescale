// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * What a successful write refreshes, wherever it was made.
 *
 * Device state reaches the browser by polling, so after a write the screens
 * showing that state would otherwise wait out their own poll clocks before
 * showing what the operator just did — and they would come round at
 * different moments, which is how one page shows a device in Manual while
 * the chart beside it still counts it as Auto. The shared mutation cache
 * calls `refreshAfterWrite` on every success, so each write refreshes:
 *
 * * **Aggregates.** A mode-distribution chart or a device-count tile is a
 *   judgment over the whole fleet. A mutation author knows what they changed;
 *   they do not reliably know which counts on other pages counted it.
 * * **Device state.** The view-model list every device surface renders, the
 *   server-shaped node summary lists, and the per-device reads (node
 *   detail). The gateway applies a write's desired
 *   value to the view model as soon as it accepts the write, so the refetch
 *   already carries the operator's change.
 * * **The sync answers**, which a write changes as it is accepted: the write
 *   shows as pending.
 * * **Whatever a pack registers** for each family (`registerPackRefreshRoots`):
 *   its own aggregates, its own device reads, and anything else its writes
 *   change as they are accepted, such as a pack's event log.
 *
 * Only mounted queries refetch; the rest are marked stale and refetch if and
 * when something renders them. So the per-device roots cost one request per
 * open device page — in practice the page the operator wrote from — which is
 * why the cache does not need to know which device a write named (mutation
 * variables have no common shape to read it from).
 *
 * ## Why it is throttled rather than debounced
 *
 * A bulk action can land several writes inside a second, and each refetch of
 * the fleet view models walks every device on a Raspberry Pi. Debouncing
 * would bound that by waiting for the writes to stop, but it would also delay
 * the ordinary single write, which is the case an operator is watching.
 * Leading edge with a trailing sweep gives both: the first write refreshes
 * immediately, everything inside the window is absorbed, and if anything was
 * absorbed one more refresh runs at the end so the last state is not lost.
 */

import type { QueryClient } from '@tanstack/react-query'

// Relative, not `@/…`: this module ships as public API, and consumers
// typecheck it against their own `paths`.
import { dashboardKeys } from '../dashboard.keys'
import { syncStatusKeys } from '../sync-status.keys'
import { deviceKeys } from '../../../entities/device/api/device.keys'
import { nodeKeys } from '../../../entities/node/api/node.keys'

type QueryRoot = readonly unknown[]

/**
 * Fleet aggregates every product has.
 *
 * Deliberately narrower than the key factories' own roots: `dashboardKeys.all`
 * would drag the trend queries along, and a device changing mode says nothing
 * about last week's temperatures.
 */
export const CORE_AGGREGATE_ROOTS: readonly QueryRoot[] = [
  dashboardKeys.statsAll(),
]

/** Every core read that renders one device's current state. */
export const CORE_DEVICE_STATE_ROOTS: readonly QueryRoot[] = [
  deviceKeys.viewModels(),
  nodeKeys.lists(),
  nodeKeys.details(),
]

/**
 * The gateway's sync judgment for every device and fleet answer.
 *
 * A write refreshes it so the control shows its write as pending on the read
 * that follows; that answer is what `refresh-on-echo` watches for the device's
 * confirmation. The echo refresh does not include it: it was triggered by a
 * fresh copy.
 */
export const SYNC_STATUS_ROOTS: readonly QueryRoot[] = [syncStatusKeys.all]

/**
 * What a pack adds to each family.
 *
 * Core cannot name a pack's surfaces -- a per-kind mode chart, the raw kind
 * properties behind a device's tabs, an event log -- so a pack declares them
 * on `WebPack` and composition registers them here. Unregistered, such a
 * surface still works; it just waits out its own poll clock after a write.
 */
export interface PackRefreshRoots {
  /** Fleet aggregates: refreshed after a write and after a device's echo. */
  readonly aggregate?: readonly QueryRoot[]
  /** Reads of one device's current state: refreshed after a write and an echo. */
  readonly deviceState?: readonly QueryRoot[]
  /** Anything else a write changes as it is accepted: refreshed after a write. */
  readonly postWrite?: readonly QueryRoot[]
}

// Keyed by pack id, so composing a pack twice registers it once.
const packRoots = new Map<string, PackRefreshRoots>()

export function registerPackRefreshRoots(
  packId: string,
  roots: PackRefreshRoots
): void {
  packRoots.set(packId, roots)
}

/** Drop every pack contribution. For tests, which compose packs per case. */
export function resetPackRefreshRoots(): void {
  packRoots.clear()
}

function packRootsOf(family: keyof PackRefreshRoots): QueryRoot[] {
  return [...packRoots.values()].flatMap(roots => [...(roots[family] ?? [])])
}

/** Core's roots plus every pack's, read at sweep time: packs register after load. */
function writeRoots(): readonly QueryRoot[] {
  return [
    ...CORE_AGGREGATE_ROOTS,
    ...packRootsOf('aggregate'),
    ...CORE_DEVICE_STATE_ROOTS,
    ...packRootsOf('deviceState'),
    ...SYNC_STATUS_ROOTS,
    ...packRootsOf('postWrite'),
  ]
}

function echoRoots(): readonly QueryRoot[] {
  return [
    ...CORE_AGGREGATE_ROOTS,
    ...packRootsOf('aggregate'),
    ...CORE_DEVICE_STATE_ROOTS,
    ...packRootsOf('deviceState'),
  ]
}

/** How long one refresh suppresses the next. */
export const POST_WRITE_THROTTLE_MS = 1_000

/**
 * A leading-edge throttle with a trailing sweep, over a fixed set of roots.
 */
function makeThrottledInvalidator(
  roots: () => readonly QueryRoot[],
  throttleMs: number = POST_WRITE_THROTTLE_MS
): {
  invalidate: (queryClient: QueryClient) => void
  reset: () => void
} {
  let cooldown: ReturnType<typeof setTimeout> | null = null
  let absorbed = false

  function sweep(queryClient: QueryClient): void {
    for (const queryKey of roots()) {
      void queryClient.invalidateQueries({ queryKey })
    }
  }

  function invalidate(queryClient: QueryClient): void {
    if (cooldown !== null) {
      absorbed = true
      return
    }

    sweep(queryClient)

    cooldown = setTimeout(() => {
      cooldown = null
      if (!absorbed) return
      absorbed = false
      // Something changed while we were suppressing. Run once more so the
      // surfaces end the burst describing the settled state.
      invalidate(queryClient)
    }, throttleMs)
  }

  return {
    invalidate,
    reset: () => {
      if (cooldown !== null) clearTimeout(cooldown)
      cooldown = null
      absorbed = false
    },
  }
}

const afterWrite = makeThrottledInvalidator(writeRoots)

/**
 * Its own window, so an echo that lands a moment after the write that caused
 * it is not absorbed into the write's window and dropped until the sweep.
 */
const afterEcho = makeThrottledInvalidator(echoRoots)

/** Refresh everything a write can change, at most once per throttle window. */
export function refreshAfterWrite(queryClient: QueryClient): void {
  afterWrite.invalidate(queryClient)
}

/**
 * Refresh device state and aggregates after a device confirmed a write.
 *
 * Called by `refresh-on-echo`; same throttle rule as a write.
 */
export function refreshAfterEcho(queryClient: QueryClient): void {
  afterEcho.invalidate(queryClient)
}

/**
 * Drop any in-flight throttle window.
 *
 * For tests, which would otherwise leak a timer between cases and see the
 * first call of one case suppressed by the last call of another.
 */
export function resetPostWriteRefresh(): void {
  afterWrite.reset()
  afterEcho.reset()
}
