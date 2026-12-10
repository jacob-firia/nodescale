// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The fleet hook's contract.
 *
 * Two things are worth pinning. First, that it asks **once** — the reason this
 * hook exists rather than fifty mounted copies of `useNvSync` is request
 * count, and a change that quietly re-introduced per-row polling would still
 * render correctly. Second, that a node it has nothing to say about comes back
 * as null rather than as an invented verdict, because a table renders every
 * row whether or not the gateway has an opinion about it.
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

const { fetchResource } = await import('../lib/api-client')
const mockFetch = vi.mocked(fetchResource)

const { useFleetSync } = await import('./use-fleet-sync')
const { Timestamp } = await import('../lib/timestamp')

const PROPS = [
  { featureSet: 'envsns', property: 'sample_interval' },
  { featureSet: 'envsns', property: 'heater_en' },
]
/** What `properties` above serialises to, sorted. */
const FIELDS = 'envsns.heater_en,envsns.sample_interval'

function block(overrides: Record<string, unknown> = {}) {
  return {
    desired: 2,
    reported: 0,
    syncStatus: 'pending',
    quality: 'good',
    autoCaptured: false,
    stuck: false,
    reason: null,
    pendingSince: new Timestamp(1_700_000_000_000),
    sentAt: null,
    errorMessage: null,
    undoValue: 0,
    isWritable: true,
    isPersistent: true,
    isVolatile: false,
    ...overrides,
  }
}

function node(properties: Record<string, unknown>) {
  return {
    readStatus: 'ok',
    online: true,
    quality: 'good',
    commissionedAt: null,
    properties,
  }
}

function fleetResponse(nodes: Record<string, unknown> = {}) {
  return {
    nodes: {
      'wp-1': node({ envsns: { sample_interval: block() } }),
      ...nodes,
    },
    unknownNodes: [],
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
 * The answer the gateway is currently giving. Held here as well as on the
 * mock so the prefetch below can seed the cache **without** going through
 * `fetchResource` — every recorded call is then the hook's own, which is what
 * lets a test assert on the URL the hook builds. A prefetch through the mock
 * would record a URL the helper derived itself, so a test of the hook's URL
 * would assert on a string the test had written, and would survive deleting
 * the `fields` selection from the production query.
 */
interface FleetAnswer {
  nodes: Record<string, ReturnType<typeof node>>
  unknownNodes: string[]
}

let currentResponse: FleetAnswer = fleetResponse()

function setResponse(r: FleetAnswer) {
  currentResponse = r
  mockFetch.mockResolvedValue(r)
}

/**
 * Renders with the first answer already in cache, so there is no async gap —
 * which is what keeps this file free of the banned `waitFor`.
 */
async function renderReady(
  queryClient: QueryClient,
  params: Parameters<typeof useFleetSync>[0] = { properties: PROPS }
) {
  const fields = params.properties
    .map(p => `${p.featureSet}.${p.property}`)
    .sort()
    .join(',')
  await queryClient.prefetchQuery({
    queryKey: ['sync-status', 'fleet', fields],
    queryFn: async () => currentResponse,
  })
  return renderHook(() => useFleetSync(params), {
    wrapper: makeWrapper(queryClient),
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  setResponse(fleetResponse())
})

describe('what it asks the gateway', () => {
  it('asks once for the whole fleet, not once per node', async () => {
    // The claim is that request count does not scale with the fleet, so the
    // answer here carries three nodes. Mounted on a cold client so the count
    // is the hook's own and nothing else's.
    setResponse(
      fleetResponse({
        'wp-2': node({ envsns: { sample_interval: block() } }),
        'wp-3': node({ envsns: { sample_interval: block() } }),
      })
    )
    renderHook(() => useFleetSync({ properties: PROPS }), {
      wrapper: makeWrapper(makeClient()),
    })
    expect(mockFetch).toHaveBeenCalledTimes(1)
  })

  it('names only the properties the surface renders', async () => {
    await renderReady(makeClient())
    expect(mockFetch.mock.calls[0]?.[0]).toBe(
      `/nodes/properties?fields=${encodeURIComponent(FIELDS)}`
    )
  })

  it('asks the same question the same way whatever order it was given in', async () => {
    // Two tables listing the same two properties are one question. Keyed on
    // the unsorted selection they would be two cache entries polling one URL,
    // and could briefly disagree about the same node.
    const client = makeClient()
    await renderReady(client, { properties: PROPS })
    await renderReady(client, { properties: [...PROPS].reverse() })
    const fleetQueries = client
      .getQueryCache()
      .findAll({ queryKey: ['sync-status', 'fleet'] })
    expect(fleetQueries).toHaveLength(1)
  })

  it('does not call out at all with nothing to ask about', async () => {
    renderHook(() => useFleetSync({ properties: [] }), {
      wrapper: makeWrapper(makeClient()),
    })
    expect(mockFetch).not.toHaveBeenCalled()
  })
})

describe('what it hands each row', () => {
  it('gives a diverged node its marker', async () => {
    const { result } = await renderReady(makeClient())
    const marker = result.current.get('wp-1', 'envsns', 'sample_interval')
    expect(marker?.state).toBe('pending')
    expect(marker?.transition).toEqual({ from: 0, to: 2 })
  })

  it('says nothing about a node it has no answer for', async () => {
    const { result } = await renderReady(makeClient())
    // A table renders every row. A row the gateway has no opinion about must
    // get null and fall back to its own value — not a manufactured verdict.
    expect(result.current.get('wp-99', 'envsns', 'sample_interval')).toBeNull()
  })

  it('says nothing about a property this node has never been written', async () => {
    const { result } = await renderReady(makeClient())
    expect(result.current.get('wp-1', 'envsns', 'heater_en')).toBeNull()
  })
})

describe('what it hands back, render over render', () => {
  it('returns the same object while the answer is unchanged', async () => {
    // Callers name this result in dependency arrays — that is the ordinary way
    // to use a hook. A fresh wrapper each render undoes the memoisation of
    // everything inside it, and the site map turned that into an unbounded
    // render loop: the new identity reached a marker popover's children, and
    // a map popup that re-measures itself when its children change pans the
    // map, which renders the markers again.
    const { result, rerender } = await renderReady(makeClient())
    const first = result.current
    rerender()
    expect(result.current).toBe(first)
  })

  it('keeps `get` and `getPair` stable too, so a memo below can hold', async () => {
    const { result, rerender } = await renderReady(makeClient())
    const { get, getPair } = result.current
    rerender()
    expect(result.current.get).toBe(get)
    expect(result.current.getPair).toBe(getPair)
  })

  it('gives the same marker object for the same question', async () => {
    // Two hundred `React.memo` markers take one of these as a prop each. A new
    // object per call would re-render every one of them on any zoom or filter.
    const { result } = await renderReady(makeClient())
    const once = result.current.get('wp-1', 'envsns', 'sample_interval')
    expect(result.current.get('wp-1', 'envsns', 'sample_interval')).toBe(once)
  })
})

describe('the reported and target pair', () => {
  it('hands back both halves for a node', async () => {
    const { result } = await renderReady(makeClient())
    const pair = result.current.getPair<number>(
      'wp-1',
      'envsns',
      'sample_interval'
    )

    expect(pair.reported).toBe(0)
    expect(pair.target).toBe(2)
  })

  it('has no pair for a node the answer does not cover', async () => {
    const { result } = await renderReady(makeClient())
    const pair = result.current.getPair(
      'wp-absent',
      'envsns',
      'sample_interval'
    )

    expect(pair.reported).toBeUndefined()
    expect(pair.target).toBeUndefined()
  })

  it('returns one identity per question, so memoised rows stay memoised', async () => {
    const { result } = await renderReady(makeClient())
    const first = result.current.getPair('wp-1', 'envsns', 'sample_interval')
    const second = result.current.getPair('wp-1', 'envsns', 'sample_interval')

    expect(first).toBe(second)
  })
})
