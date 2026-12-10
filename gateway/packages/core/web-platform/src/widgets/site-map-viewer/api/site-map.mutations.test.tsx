// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Where the marker ends up when a position write does not come back clean.
 *
 * Dragging a device snaps the pin to its new spot before the request leaves
 * the browser. Everything here is about the one decision that follows: put it
 * back, or leave it. Getting that wrong is invisible in review and obvious in
 * the field — a pin that jumps back tells an operator the move did not save,
 * and if the write actually landed, the map now disagrees with the gateway
 * with nothing on screen to say so.
 *
 * The rule these pin down: move the pin back only when the gateway said it
 * did not store the position. A 5xx or a dropped socket is not that. The
 * gateway commits before it answers, so those cases are genuinely unknown,
 * and the honest response is to leave the pin and say we could not confirm.
 *
 * Assertions read the query cache rather than the DOM. Leaflet does not run
 * under jsdom, so marker elements are not available at this tier, and the
 * cache is what the marker reads anyway.
 */

import { describe, expect, it, vi, beforeEach } from 'vitest'
import { renderHook } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import React from 'react'
import { ZodError } from 'zod'
import { NODE_SET } from '../../../shared/config'

vi.mock('../../../shared/lib/api-client', () => ({
  fetchResource: vi.fn(),
  mutateResource: vi.fn(),
  getApiBaseUrl: vi.fn().mockReturnValue('/api/v1'),
}))

vi.mock('../../../shared/lib/toast', () => ({
  showSuccessToast: vi.fn(),
  showErrorToast: vi.fn(),
}))

const { mutateResource } = await import('../../../shared/lib/api-client')
const mockMutate = vi.mocked(mutateResource)

const { showErrorToast } = await import('../../../shared/lib/toast')
const mockErrorToast = vi.mocked(showErrorToast)

const { useUpdateNodePosition } = await import('./site-map.mutations')
const { useSiteMapStore } = await import('./site-map.store')
const { nodeKeys } =
  await import('../../../entities/node/api/node.keys')
const { ApiError, ValidationError } =
  await import('../../../shared/lib/api-errors')

const NODE = 'wp-1'
const OTHER = 'wp-2'

const OLD_LAT = 33.45
const OLD_LNG = -112.07
const NEW_LAT = 40.123456
const NEW_LNG = -40.987654

/** A coordinate written into the other row's cache entry after the confirm. */
const OTHER_MOVED_LAT = 41.5

const LIST_KEY = nodeKeys.list({ page: 1 })

function makeClient(): QueryClient {
  return new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
}

function wrapper(client: QueryClient) {
  return function Wrapper({ children }: { children: React.ReactNode }) {
    return React.createElement(QueryClientProvider, { client }, children)
  }
}

function seedList(client: QueryClient): void {
  client.setQueryData(LIST_KEY, {
    items: [
      { id: NODE, name: 'One', lat: OLD_LAT, lng: OLD_LNG },
      { id: OTHER, name: 'Two', lat: 40.0, lng: -100.0 },
    ],
    total: 2,
  })
}

function cachedRow(
  client: QueryClient,
  id: string
): { lat: number | null; lng: number | null } {
  const data = client.getQueryData(LIST_KEY) as
    | { items: Array<{ id: string; lat: number | null; lng: number | null }> }
    | undefined
  const row = data?.items.find(item => item.id === id)
  if (!row) throw new Error(`row ${id} missing from the cache`)
  return { lat: row.lat, lng: row.lng }
}

function apiError(status: number): InstanceType<typeof ApiError> {
  return new ApiError({
    type: 'about:blank',
    title: 'Test',
    status,
    detail: `status ${status}`,
    requestId: 'req-test',
  })
}

/**
 * Yield to the macrotask queue so every pending microtask has run.
 *
 * `handleConfirm` fires the mutation and returns without awaiting it, which
 * is the point of the change under test — an onClick handler discards the
 * promise, so awaiting it there only produced uncaught rejections. That
 * leaves the test needing its own settle, and one `setTimeout(0)` is enough:
 * the request is mocked, so the whole chain from `mutate` through `onError`
 * is microtasks with no timer in it. Deterministic, unlike `waitFor`, which
 * this tier bans because it can hang forever.
 */
function flush(): Promise<void> {
  return new Promise(resolve => setTimeout(resolve, 0))
}

/** Drag `wp-1` to the new coordinates and let the mutation settle. */
async function drag(client: QueryClient): Promise<void> {
  const { result } = renderHook(() => useUpdateNodePosition(), {
    wrapper: wrapper(client),
  })

  useSiteMapStore.setState({
    repositioning: {
      isActive: true,
      target: 'node',
      nodeId: NODE,
      currentDragPosition: { lat: NEW_LAT, lng: NEW_LNG },
    },
  })

  await result.current.handleConfirm()
  await flush()
}

describe('useUpdateNodePosition', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    useSiteMapStore.setState({
      repositioning: {
        isActive: false,
        target: null,
        nodeId: null,
        currentDragPosition: null,
      },
    })
  })

  it('an in-band rejection puts the marker back', async () => {
    mockMutate.mockResolvedValue({
      status: 'failed',
      failedProperties: { [NODE_SET]: ['lat: refused'] },
    } as never)

    const client = makeClient()
    seedList(client)
    await drag(client)

    expect(cachedRow(client, NODE)).toEqual({ lat: OLD_LAT, lng: OLD_LNG })
  })

  it('an HTTP 404 puts the marker back', async () => {
    // The node was deleted while the map was open. Nothing was stored, so
    // leaving the pin would show a device at a position no record holds.
    mockMutate.mockRejectedValue(apiError(404))

    const client = makeClient()
    seedList(client)
    await drag(client)

    expect(cachedRow(client, NODE)).toEqual({ lat: OLD_LAT, lng: OLD_LNG })
  })

  it('a dropped connection leaves the marker where the operator put it', async () => {
    // What `fetch` throws when the socket dies mid-request. This is the whole
    // reason the phase exists: the write may well have landed.
    mockMutate.mockRejectedValue(new TypeError('Failed to fetch'))

    const client = makeClient()
    seedList(client)
    await drag(client)

    expect(cachedRow(client, NODE)).toEqual({ lat: NEW_LAT, lng: NEW_LNG })
  })

  it('an HTTP 500 leaves the marker where the operator put it', async () => {
    // The gateway commits the write before it builds the response, so a 500
    // says nothing about whether the position was stored.
    mockMutate.mockRejectedValue(apiError(500))

    const client = makeClient()
    seedList(client)
    await drag(client)

    expect(cachedRow(client, NODE)).toEqual({ lat: NEW_LAT, lng: NEW_LNG })
  })

  it('a response we could not parse leaves the marker alone', async () => {
    // The gateway answered 200 and did the work; only our reading of the
    // body is broken.
    mockMutate.mockRejectedValue(new ValidationError(new ZodError([])))

    const client = makeClient()
    seedList(client)
    await drag(client)

    expect(cachedRow(client, NODE)).toEqual({ lat: NEW_LAT, lng: NEW_LNG })
  })

  it('the unconfirmed message never claims the write failed', async () => {
    mockMutate.mockRejectedValue(new TypeError('Failed to fetch'))

    const client = makeClient()
    seedList(client)
    await drag(client)

    expect(mockErrorToast).toHaveBeenCalledWith(expect.anything(), {
      errorMessage:
        "Couldn't confirm the new position — reload to see what the gateway has",
    })
    const [, options] = mockErrorToast.mock.calls[0] as [
      unknown,
      { errorMessage: string },
    ]
    expect(options.errorMessage.toLowerCase()).not.toContain('failed')
  })

  it('a rollback does not disturb another device that moved meanwhile', async () => {
    // The rollback restores only the dragged device's position. Snapshotting
    // every query under the shared `lists()` prefix and replaying whole objects
    // would discard any fleet data that arrived after the drag started.
    mockMutate.mockRejectedValue(apiError(422))

    const client = makeClient()
    seedList(client)

    const { result } = renderHook(() => useUpdateNodePosition(), {
      wrapper: wrapper(client),
    })
    useSiteMapStore.setState({
      repositioning: {
        isActive: true,
        target: 'node',
        nodeId: NODE,
        currentDragPosition: { lat: NEW_LAT, lng: NEW_LNG },
      },
    })

    const settled = result.current.handleConfirm()

    // A second device reports a new position while our write is in flight.
    const current = client.getQueryData(LIST_KEY) as {
      items: Array<{ id: string; lat: number; lng: number }>
      total: number
    }
    client.setQueryData(LIST_KEY, {
      ...current,
      items: current.items.map(item =>
        item.id === OTHER ? { ...item, lat: OTHER_MOVED_LAT } : item
      ),
    })

    await settled
    await flush()

    expect(cachedRow(client, NODE)).toEqual({ lat: OLD_LAT, lng: OLD_LNG })
    expect(cachedRow(client, OTHER).lat).toBe(OTHER_MOVED_LAT)
  })

  it('a failing write settles without an unhandled rejection', async () => {
    // `handleConfirm` is wired straight to onClick, which discards whatever it
    // returns. Awaiting the mutation inside it turned every failure into an
    // uncaught promise rejection in the console.
    mockMutate.mockRejectedValue(new TypeError('Failed to fetch'))

    const client = makeClient()
    seedList(client)

    await expect(drag(client)).resolves.toBeUndefined()
  })
})
