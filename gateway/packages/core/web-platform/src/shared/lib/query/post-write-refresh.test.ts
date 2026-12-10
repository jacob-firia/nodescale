// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The post-write refresh: which surfaces it reaches, and at what rate.
 *
 * Two failures sit on either side of it. Too little, and a screen disagrees
 * with itself after the operator's own write — a device's badge reads Manual
 * while the distribution chart beside it still counts it as Auto. Too much,
 * and a bulk action recounts the fleet and refetches every device view model
 * once per write, on a Raspberry Pi, for every open browser. So these cover
 * both edges: the first write refreshes immediately, a burst costs a bounded
 * number of refreshes, and the settled state is never the one that gets
 * dropped.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { QueryClient } from '@tanstack/react-query'

import {
  CORE_AGGREGATE_ROOTS,
  CORE_DEVICE_STATE_ROOTS,
  POST_WRITE_THROTTLE_MS,
  SYNC_STATUS_ROOTS,
  refreshAfterEcho,
  refreshAfterWrite,
  registerPackRefreshRoots,
  resetPackRefreshRoots,
  resetPostWriteRefresh,
} from './post-write-refresh'
import { dashboardKeys } from '../dashboard.keys'
import { deviceKeys } from '../../../entities/device/api/device.keys'
import { nodeKeys } from '../../../entities/node/api/node.keys'
import { syncStatusKeys } from '../sync-status.keys'

const ROOT_COUNT =
  CORE_AGGREGATE_ROOTS.length +
  CORE_DEVICE_STATE_ROOTS.length +
  SYNC_STATUS_ROOTS.length

function makeClient() {
  return new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
}

describe('the rate of refreshes after writes', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    resetPostWriteRefresh()
  })

  afterEach(() => {
    resetPostWriteRefresh()
    vi.useRealTimers()
  })

  it('refreshes on the first write without waiting out a window', () => {
    // Leading edge: the ordinary case is one operator making one change and
    // watching for it.
    const qc = makeClient()
    const spy = vi.spyOn(qc, 'invalidateQueries')

    refreshAfterWrite(qc)

    expect(spy).toHaveBeenCalledTimes(ROOT_COUNT)
  })

  it('absorbs a burst into one refresh while the window is open', () => {
    const qc = makeClient()
    const spy = vi.spyOn(qc, 'invalidateQueries')

    for (let i = 0; i < 50; i += 1) refreshAfterWrite(qc)

    // One sweep, not fifty — the count is per root, not per write.
    expect(spy).toHaveBeenCalledTimes(ROOT_COUNT)
  })

  it('refreshes once more after a burst so the settled state is not lost', () => {
    const qc = makeClient()
    const spy = vi.spyOn(qc, 'invalidateQueries')

    refreshAfterWrite(qc) // leading edge
    refreshAfterWrite(qc) // absorbed
    spy.mockClear()

    vi.advanceTimersByTime(POST_WRITE_THROTTLE_MS)

    // The absorbed write changed something nothing has asked about yet.
    expect(spy).toHaveBeenCalledTimes(ROOT_COUNT)
  })

  it('stays quiet after a lone write, once its window closes', () => {
    const qc = makeClient()
    const spy = vi.spyOn(qc, 'invalidateQueries')

    refreshAfterWrite(qc)
    spy.mockClear()

    vi.advanceTimersByTime(POST_WRITE_THROTTLE_MS * 3)

    // Nothing was absorbed, so there is nothing to catch up on.
    expect(spy).not.toHaveBeenCalled()
  })

  it('refreshes again once the window has closed', () => {
    const qc = makeClient()
    const spy = vi.spyOn(qc, 'invalidateQueries')

    refreshAfterWrite(qc)
    vi.advanceTimersByTime(POST_WRITE_THROTTLE_MS)
    spy.mockClear()

    refreshAfterWrite(qc)

    // Throttling bounds the rate; it must not latch off after one burst.
    expect(spy).toHaveBeenCalledTimes(ROOT_COUNT)
  })
})

describe('which roots get refreshed', () => {
  it('leaves the trend queries alone', () => {
    // Trends describe history. A device changing mode this second says
    // nothing about last week's temperatures.
    const roots = CORE_AGGREGATE_ROOTS.map(root => JSON.stringify(root))
    expect(roots).not.toContain(JSON.stringify(dashboardKeys.all))
    const trends = JSON.stringify(dashboardKeys.temperatureTrends())
    expect(roots.some(root => trends.startsWith(root.slice(0, -1)))).toBe(false)
  })

  it('covers every device-count filter through one root', () => {
    // Callers hold separate cache entries per role filter; prefix
    // matching is what lets one invalidation reach all of them.
    const root = dashboardKeys.statsAll()
    const filtered = dashboardKeys.stats({ role: 'env_sensor' })
    expect(filtered.slice(0, root.length)).toEqual([...root])
  })

  it('reaches one device detail through the detail root', () => {
    // The refresh cannot know which device a write named, so it relies on
    // prefix matching from the root to whichever detail page is mounted.
    const root = nodeKeys.details()
    expect(nodeKeys.detail('N-1').slice(0, root.length)).toEqual([...root])
  })

  it('shows the write as pending on the sync answer that follows it', () => {
    // The echo refresh watches that answer for the device's confirmation, so
    // it has to see the write go in flight first.
    const root = SYNC_STATUS_ROOTS[0] ?? []
    expect(syncStatusKeys.detail('N-1').slice(0, root.length)).toEqual([...root])
    expect(
      syncStatusKeys.fleet('envsns.sample_interval').slice(0, root.length)
    ).toEqual([...root])
  })

  it('leaves the battery trends alone', () => {
    // History again: a write does not change the last day of battery charge.
    const roots = CORE_DEVICE_STATE_ROOTS.map(root => JSON.stringify(root))
    expect(roots).not.toContain(JSON.stringify(deviceKeys.all))
  })
})

describe('roots a pack registers', () => {
  // Core cannot name a pack's surfaces, so a pack registers them at
  // composition; these pin that each family lands on the right refresh.
  const AGGREGATE = ['pack', 'aggregate'] as const
  const DEVICE_STATE = ['pack', 'device-state'] as const
  const POST_WRITE = ['pack', 'post-write'] as const

  beforeEach(() => {
    resetPostWriteRefresh()
    registerPackRefreshRoots('pack', {
      aggregate: [AGGREGATE],
      deviceState: [DEVICE_STATE],
      postWrite: [POST_WRITE],
    })
  })

  afterEach(() => {
    resetPackRefreshRoots()
    resetPostWriteRefresh()
  })

  function refreshedBy(refresh: (qc: QueryClient) => void): string[] {
    const qc = makeClient()
    const spy = vi.spyOn(qc, 'invalidateQueries')
    refresh(qc)
    return spy.mock.calls.map(c => JSON.stringify(c[0]?.queryKey))
  }

  it('refreshes every family after a write', () => {
    const keys = refreshedBy(refreshAfterWrite)

    expect(keys).toContain(JSON.stringify(AGGREGATE))
    expect(keys).toContain(JSON.stringify(DEVICE_STATE))
    expect(keys).toContain(JSON.stringify(POST_WRITE))
  })

  it('refreshes aggregates and device state after an echo, not the rest', () => {
    const keys = refreshedBy(refreshAfterEcho)

    expect(keys).toContain(JSON.stringify(AGGREGATE))
    expect(keys).toContain(JSON.stringify(DEVICE_STATE))
    expect(keys).not.toContain(JSON.stringify(POST_WRITE))
  })

  it('registers a pack once however often it is composed', () => {
    registerPackRefreshRoots('pack', { aggregate: [AGGREGATE] })

    const keys = refreshedBy(refreshAfterWrite)

    expect(keys.filter(k => k === JSON.stringify(AGGREGATE))).toHaveLength(1)
  })
})
