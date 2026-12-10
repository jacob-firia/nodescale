// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The declarative hook's contract.
 *
 * What is worth pinning here is the shape of Undo, because the whole argument
 * for replacing Cancel with it is that it is *not a special operation*. If it
 * ever acquired its own endpoint, its own verb, or its own offline carve-out,
 * it would be Cancel again under a friendlier name — and Cancel's problem was
 * never the word, it was claiming an unsend the system cannot perform.
 */

import { describe, expect, it, vi, beforeEach } from 'vitest'
import { renderHook } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import React from 'react'

vi.mock('../lib/api-client', () => ({
  fetchResource: vi.fn(),
  mutateResource: vi.fn(),
  getApiBaseUrl: vi.fn().mockReturnValue('/api/v1'),
}))

const { fetchResource, mutateResource } =
  await import('../lib/api-client')
const mockFetch = vi.mocked(fetchResource)
const mockMutate = vi.mocked(mutateResource)

const { useNvSync, nvSyncPollInterval } = await import('./use-nv-sync')
const { zPropertySyncStatusResponse } = await import(
  '../api/generated/zod.gen'
)
const { Timestamp } = await import('../lib/timestamp')

const NODE = 'wp-1'

function block(overrides: Record<string, unknown> = {}) {
  return {
    desired: 185,
    reported: 180,
    syncStatus: 'pending',
    quality: 'good',
    autoCaptured: false,
    stuck: false,
    reason: null,
    pendingSince: new Timestamp(1_700_000_000_000),
    sentAt: null,
    errorMessage: null,
    undoValue: 180,
    isWritable: true,
    isPersistent: true,
    isVolatile: false,
    ...overrides,
  }
}

function syncResponse(
  props: Record<string, unknown> = { sample_interval: block() }
) {
  return {
    nodeId: NODE,
    online: true,
    properties: { envsns: props },
  }
}

function makeWrapper(queryClient: QueryClient) {
  return function Wrapper({ children }: { children: React.ReactNode }) {
    return (
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    )
  }
}

function makeClient() {
  return new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
}

/**
 * Renders the hook and returns once the first poll's data is in the cache.
 *
 * Prefetching into the client rather than waiting on a render is what keeps
 * this file free of the banned `waitFor` — the query resolves from cache on
 * the very first render, so there is no async gap to poll for.
 */
async function renderReady(
  queryClient: QueryClient,
  params: Parameters<typeof useNvSync>[0] = { nodeId: NODE }
) {
  await queryClient.prefetchQuery({
    queryKey: ['sync-status', NODE],
    queryFn: () =>
      mockFetch(
        `/nodes/${NODE}/properties/sync`,
        zPropertySyncStatusResponse
      ),
  })
  return renderHook(() => useNvSync(params), {
    wrapper: makeWrapper(queryClient),
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  mockFetch.mockResolvedValue(syncResponse())
  mockMutate.mockResolvedValue({ status: 'queued' })
})

describe('what the hook shows', () => {
  it('leads with the operator’s intent, because this is a control', async () => {
    const { result } = await renderReady(makeClient())
    expect(result.current.get('envsns', 'sample_interval').displayValue).toBe(
      185
    )
  })

  it('says nothing about a property nobody has written', async () => {
    const state = (await renderReady(makeClient())).result.current.get(
      'envsns',
      'temp_high'
    )
    // Not "synced" — the gateway has no opinion, so the surface falls back to
    // its own data rather than being handed an invented verdict.
    expect(state.marker).toBeNull()
    expect(state.displayValue).toBeUndefined()
  })
})

describe('the reported and target pair', () => {
  it('hands back both halves of a write that has not landed', async () => {
    const { result } = await renderReady(makeClient())
    const state = result.current.get<number>('envsns', 'sample_interval')

    expect(state.reported).toBe(180)
    expect(state.target).toBe(185)
  })

  it('still hands back both halves once the write has landed', async () => {
    // The gateway drops the transition on convergence. A pair sourced from it
    // would disappear at exactly the moment an operator wants to read that the
    // two agree, so the pair is read off the judged block instead.
    mockFetch.mockResolvedValue(
      syncResponse({
        sample_interval: block({
          desired: 185,
          reported: 185,
          syncStatus: 'synced',
          pendingSince: null,
          undoValue: null,
        }),
      })
    )
    const { result } = await renderReady(makeClient())
    const state = result.current.get<number>('envsns', 'sample_interval')

    expect(state.marker?.transition).toBeNull()
    expect(state.reported).toBe(185)
    expect(state.target).toBe(185)
  })

  it('carries a boot-captured target like any other', async () => {
    // Nobody wrote this one; the gateway read it off the device at boot. It is
    // still the value the gateway would restore, so it is still the target.
    mockFetch.mockResolvedValue(
      syncResponse({
        sample_interval: block({
          desired: 175,
          reported: 175,
          autoCaptured: true,
        }),
      })
    )
    const { result } = await renderReady(makeClient())

    expect(result.current.get<number>('envsns', 'sample_interval').target).toBe(
      175
    )
  })

  it('has no pair for a property the gateway knows nothing about', async () => {
    const state = (await renderReady(makeClient())).result.current.get(
      'envsns',
      'temp_high'
    )

    expect(state.reported).toBeUndefined()
    expect(state.target).toBeUndefined()
  })
})

describe('how often the sync answer is read', () => {
  const waiting = {
    online: true,
    properties: { envsns: { sample_interval: { syncStatus: 'pending' } } },
  }

  it('reads every two seconds while a write waits on an online device', () => {
    // The echo it is waiting for is what refreshes the device's reported state.
    expect(nvSyncPollInterval(waiting)).toBe(2_000)
  })

  it('rests at five seconds when nothing is waiting', () => {
    const settled = {
      online: true,
      properties: { envsns: { sample_interval: { syncStatus: 'synced' } } },
    }
    expect(nvSyncPollInterval(settled)).toBe(5_000)
  })

  it('rests while the device is offline, since no echo can come', () => {
    expect(nvSyncPollInterval({ ...waiting, online: false })).toBe(5_000)
  })

  it('rests before the first answer', () => {
    expect(nvSyncPollInterval(undefined)).toBe(5_000)
  })
})
