// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The echo refresh: device state is re-read when the device confirms a write.
 *
 * A write refreshes what it changed once, when the gateway accepts it. The
 * reported half of the change, the mode the device is actually in, arrives
 * later, with the device's echo. Without a second refresh then, every screen
 * waits out its own poll clock after the operator's action.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { QueryClient } from '@tanstack/react-query'

import {
  hasConverged,
  inFlightPaths,
  subscribeRefreshOnEcho,
} from './refresh-on-echo'
import { resetPostWriteRefresh } from './post-write-refresh'
import { deviceKeys } from '../../../entities/device/api/device.keys'
import { syncStatusKeys } from '../sync-status.keys'
import { NODE_SET } from '../../config'

function block(syncStatus: string) {
  return { syncStatus }
}

function device(props: Record<string, string>) {
  const properties: Record<string, Record<string, { syncStatus: string }>> = {}
  for (const [path, status] of Object.entries(props)) {
    const [fs, prop] = path.split('.') as [string, string]
    properties[fs] = { ...(properties[fs] ?? {}), [prop]: block(status) }
  }
  return { nodeId: 'N-1', online: true, properties }
}

describe('which properties are still waiting for the device', () => {
  it('reads a device answer', () => {
    const paths = inFlightPaths(
      device({ 'envsns.sample_interval': 'pending', 'pwr.tsCfg': 'synced' })
    )
    expect([...paths]).toEqual(['envsns.sample_interval'])
  })

  it('reads a fleet answer, node by node', () => {
    const paths = inFlightPaths({
      nodes: {
        'N-1': device({ 'envsns.sample_interval': 'offline' }),
        'N-2': device({ 'envsns.sample_interval': 'synced' }),
      },
    })
    expect([...paths]).toEqual(['N-1/envsns.sample_interval'])
  })

  it('treats anything unexpected as nothing in flight', () => {
    expect(inFlightPaths(undefined).size).toBe(0)
    expect(inFlightPaths({ properties: null }).size).toBe(0)
  })

  it('calls a write confirmed once it leaves the in-flight states', () => {
    expect(hasConverged(new Set(['a']), new Set())).toBe(true)
    expect(hasConverged(new Set(['a']), new Set(['a']))).toBe(false)
    expect(hasConverged(new Set(), new Set(['a']))).toBe(false)
  })
})

describe('refreshing device state on the echo', () => {
  let qc: QueryClient
  let stop: () => void

  beforeEach(() => {
    vi.useFakeTimers()
    resetPostWriteRefresh()
    qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    stop = subscribeRefreshOnEcho(qc)
  })

  afterEach(() => {
    stop()
    resetPostWriteRefresh()
    vi.useRealTimers()
  })

  /** The query keys each call to `invalidateQueries` named. */
  function refreshedKeys(spy: { mock: { calls: unknown[][] } }): unknown[] {
    return spy.mock.calls.map(
      call => (call[0] as { queryKey?: unknown } | undefined)?.queryKey
    )
  }

  function viewModelRefreshes(spy: { mock: { calls: unknown[][] } }): number {
    const target = JSON.stringify(deviceKeys.viewModels())
    return refreshedKeys(spy).filter(key => JSON.stringify(key) === target)
      .length
  }

  it('refreshes the view models when a pending write is echoed', () => {
    const key = syncStatusKeys.detail('N-1')
    qc.setQueryData(key, device({ 'envsns.sample_interval': 'pending' }))
    const spy = vi.spyOn(qc, 'invalidateQueries')

    qc.setQueryData(key, device({ 'envsns.sample_interval': 'synced' }))

    expect(viewModelRefreshes(spy)).toBe(1)
  })

  it('refreshes when a one-shot entry is dropped on delivery', () => {
    const key = syncStatusKeys.detail('N-1')
    qc.setQueryData(key, device({ [`${NODE_SET}.do_id`]: 'sent' }))
    const spy = vi.spyOn(qc, 'invalidateQueries')

    qc.setQueryData(key, device({}))

    expect(viewModelRefreshes(spy)).toBe(1)
  })

  it('does nothing while the write is still riding', () => {
    const key = syncStatusKeys.detail('N-1')
    qc.setQueryData(key, device({ 'envsns.sample_interval': 'pending' }))
    const spy = vi.spyOn(qc, 'invalidateQueries')

    qc.setQueryData(key, device({ 'envsns.sample_interval': 'pending' }))

    expect(spy).not.toHaveBeenCalled()
  })

  it('does not refresh on the first answer it sees', () => {
    // Nothing was waiting before, so nothing can have been confirmed.
    const spy = vi.spyOn(qc, 'invalidateQueries')

    qc.setQueryData(
      syncStatusKeys.detail('N-1'),
      device({ 'envsns.sample_interval': 'synced' })
    )

    expect(spy).not.toHaveBeenCalled()
  })

  it('does not re-read the sync status it was triggered by', () => {
    const key = syncStatusKeys.detail('N-1')
    qc.setQueryData(key, device({ 'envsns.sample_interval': 'pending' }))
    const spy = vi.spyOn(qc, 'invalidateQueries')

    qc.setQueryData(key, device({ 'envsns.sample_interval': 'synced' }))

    const refreshedSync = refreshedKeys(spy).some(
      key => Array.isArray(key) && key[0] === syncStatusKeys.all[0]
    )
    expect(refreshedSync).toBe(false)
  })

  /** Run one write to success through the client's mutation cache. */
  async function write(): Promise<void> {
    await qc
      .getMutationCache()
      .build(qc, { mutationFn: () => Promise.resolve('ok') })
      .execute(undefined)
  }

  // A device one hop from the gateway can echo a write about 0.2 s after
  // the gateway accepts it. The browser's first sync read after the write
  // then already says "synced", so it never sees the write waiting, while
  // the write's own view-model read was served before the echo. Without a
  // refresh here the reported state waits out the 10 s poll.
  it('refreshes when the echo beat the first answer after a write', async () => {
    const key = syncStatusKeys.detail('N-1')
    qc.setQueryData(key, device({ 'envsns.sample_interval': 'synced' }))
    await write()
    const spy = vi.spyOn(qc, 'invalidateQueries')

    qc.setQueryData(key, device({ 'envsns.sample_interval': 'synced' }))

    expect(viewModelRefreshes(spy)).toBe(1)
  })

  it('refreshes once per write, not on every answer after it', async () => {
    const key = syncStatusKeys.detail('N-1')
    qc.setQueryData(key, device({ 'envsns.sample_interval': 'synced' }))
    await write()
    const spy = vi.spyOn(qc, 'invalidateQueries')

    qc.setQueryData(key, device({ 'envsns.sample_interval': 'synced' }))
    vi.advanceTimersByTime(5_000)
    qc.setQueryData(key, device({ 'envsns.sample_interval': 'synced' }))

    expect(viewModelRefreshes(spy)).toBe(1)
  })

  it('leaves a write it sees waiting to the echo', async () => {
    const key = syncStatusKeys.detail('N-1')
    qc.setQueryData(key, device({ 'envsns.sample_interval': 'synced' }))
    await write()
    const spy = vi.spyOn(qc, 'invalidateQueries')

    qc.setQueryData(key, device({ 'envsns.sample_interval': 'pending' }))
    expect(spy).not.toHaveBeenCalled()

    qc.setQueryData(key, device({ 'envsns.sample_interval': 'synced' }))
    expect(viewModelRefreshes(spy)).toBe(1)
  })

  it('refreshes nothing on quiet answers with no write', () => {
    const key = syncStatusKeys.detail('N-1')
    qc.setQueryData(key, device({ 'envsns.sample_interval': 'synced' }))
    const spy = vi.spyOn(qc, 'invalidateQueries')

    qc.setQueryData(key, device({ 'envsns.sample_interval': 'synced' }))

    expect(spy).not.toHaveBeenCalled()
  })

  it('ignores queries that are not sync answers', () => {
    qc.setQueryData(
      ['something-else'],
      device({ 'envsns.sample_interval': 'pending' })
    )
    const spy = vi.spyOn(qc, 'invalidateQueries')

    qc.setQueryData(['something-else'], device({}))

    expect(spy).not.toHaveBeenCalled()
  })
})
