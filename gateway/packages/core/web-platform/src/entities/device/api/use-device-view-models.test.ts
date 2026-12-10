// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { beforeEach, describe, expect, it, vi } from 'vitest'

import { fetchList } from '../../../shared/lib/api-client'

import { deviceKeys } from './device.keys'
import {
  DEVICE_VIEW_MODEL_POLLING_INTERVAL,
  deviceViewModelsQueryOptions,
  fetchAllDeviceViewModels,
  type DeviceViewModelUnion,
} from './use-device-view-models'

// Drive the paginated fetch deterministically — no network, no React.
vi.mock('../../../shared/lib/api-client', () => ({ fetchList: vi.fn() }))
const mockFetchList = vi.mocked(fetchList)

// The pagination walk reads only `.items` / `.hasMore` / `.page` off the page
// envelope, and `.id` off each variant to assert ordering. Nothing here names a
// kind, because nothing under test resolves one. Minimal shapes cast through
// `unknown` suffice.
function variant(id: string): DeviceViewModelUnion {
  return { kind: 'unknown', id } as unknown as DeviceViewModelUnion
}
function page(
  items: DeviceViewModelUnion[],
  pageNum: number,
  hasMore: boolean
) {
  return {
    items,
    totalCount: 99,
    hasMore,
    page: pageNum,
    pageSize: 200,
    filterCounts: null,
  }
}

describe('deviceViewModelsQueryOptions', () => {
  it('targets the canonical converged key', () => {
    const opts = deviceViewModelsQueryOptions(10_000)
    expect(opts.queryKey).toEqual(deviceKeys.viewModels())
    expect(opts.refetchInterval).toBe(10_000)
  })

  it('treats a fetch as fresh for just under one poll', () => {
    // A remount between polls (opening a device page from the table) reuses
    // the list instead of walking the whole fleet again; a write still
    // refetches it at once, because invalidation ignores the window.
    const opts = deviceViewModelsQueryOptions(DEVICE_VIEW_MODEL_POLLING_INTERVAL)
    expect(opts.staleTime).toBeGreaterThan(0)
    expect(opts.staleTime).toBeLessThan(DEVICE_VIEW_MODEL_POLLING_INTERVAL)
  })

  it('keeps structural sharing on', () => {
    // Each poll returns the whole fleet, almost all of it unchanged. Sharing
    // hands every unchanged device its previous object back, so the table
    // rows, map markers and KPI selectors for devices that did not move do
    // not re-render on every poll.
    const opts = deviceViewModelsQueryOptions(10_000) as {
      structuralSharing?: unknown
    }
    expect(opts.structuralSharing).not.toBe(false)
  })

  it('defaults refetchInterval to false (no poll)', () => {
    expect(deviceViewModelsQueryOptions().refetchInterval).toBe(false)
  })
})

describe('fetchAllDeviceViewModels (pagination trap)', () => {
  beforeEach(() => mockFetchList.mockReset())

  it('walks every page so the COMPLETE fleet is assembled (no page-1 truncation)', async () => {
    mockFetchList
      .mockResolvedValueOnce(page([variant('T1'), variant('M1')], 1, true))
      .mockResolvedValueOnce(page([variant('T2')], 2, false))
    const all = await fetchAllDeviceViewModels()
    expect(all.map(v => v.id)).toEqual(['T1', 'M1', 'T2'])
    expect(mockFetchList).toHaveBeenCalledTimes(2)
    // The follow-up request carries the incremented page param.
    expect(mockFetchList.mock.calls[1]?.[0]).toContain('page=2')
  })

  it('makes a single request when the first page is the whole fleet', async () => {
    mockFetchList.mockResolvedValueOnce(page([variant('T1')], 1, false))
    const all = await fetchAllDeviceViewModels()
    expect(all).toHaveLength(1)
    expect(mockFetchList).toHaveBeenCalledOnce()
  })
  // A write refreshes the list twice in quick succession (the shared
  // post-write refresh, then the mode write's own refetch), and TanStack
  // cancels the first. A cancel only stops the browser's download when the
  // request carries the query's signal; without it, a large site downloaded
  // every page twice per write.
  it('hands the query signal to every page request', async () => {
    mockFetchList
      .mockResolvedValueOnce(page([variant('T1')], 1, true))
      .mockResolvedValueOnce(page([variant('T2')], 2, false))
    const { signal } = new AbortController()
    const { queryFn } = deviceViewModelsQueryOptions()
    await queryFn({ signal } as Parameters<typeof queryFn>[0])
    expect(mockFetchList).toHaveBeenCalledTimes(2)
    for (const call of mockFetchList.mock.calls) {
      expect(call[2]).toEqual({ signal })
    }
  })

  it('stops walking pages once the query is cancelled', async () => {
    const controller = new AbortController()
    mockFetchList.mockImplementationOnce(async () => {
      controller.abort()
      return page([variant('T1')], 1, true)
    })
    await expect(
      fetchAllDeviceViewModels({ signal: controller.signal })
    ).rejects.toThrow()
    expect(mockFetchList).toHaveBeenCalledOnce()
  })
})
