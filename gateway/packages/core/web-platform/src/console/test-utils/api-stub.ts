// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A stubbed gateway API for jsdom tests: `fetch` answers from a route table.
 *
 * A route's key is `METHOD /path` (e.g. `POST /v1/nodes/N-1/cmd`) or a
 * bare `/path` that answers any method; the path is what follows `/api`. A
 * route is a fixed answer or a function of the request's parsed JSON body.
 * Unknown routes answer 404. An answer goes over the wire as JSON, so a
 * fixture's Timestamps arrive as the ISO strings the gateway sends.
 */
import { vi } from 'vitest'

export interface StubAnswer {
  readonly status: number
  readonly body?: unknown
}

export type StubRoute = StubAnswer | ((body: unknown) => StubAnswer)

/** The `{ meta, data }` envelope every gateway answer arrives in. */
export function envelope(data: unknown) {
  return {
    meta: { requestId: 'r', timestamp: '2026-09-22T12:10:00Z' },
    data,
  }
}

/**
 * A value as the gateway sends it: through JSON, so a Timestamp is its ISO
 * string again, the form the generated schemas parse.
 */
export function asWire(value: unknown): unknown {
  return value === undefined ? undefined : JSON.parse(JSON.stringify(value))
}

export function stubApi(routes: Record<string, StubRoute>) {
  const fetchMock = vi.fn((url: string, init?: RequestInit) => {
    const path = url.replace(/^\/api/, '')
    const method = (init?.method ?? 'GET').toUpperCase()
    const route = routes[`${method} ${path}`] ?? routes[path]
    const body: unknown =
      typeof init?.body === 'string' ? JSON.parse(init.body) : undefined
    const answer: StubAnswer =
      route === undefined
        ? { status: 404 }
        : typeof route === 'function'
          ? route(body)
          : route
    return Promise.resolve({
      ok: answer.status >= 200 && answer.status < 300,
      status: answer.status,
      statusText: answer.status === 404 ? 'Not Found' : 'Error',
      json: () => Promise.resolve(asWire(answer.body)),
    })
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}
