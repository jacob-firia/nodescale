// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A refused session is one error, whichever request met it. Every request the
 * console makes goes through the platform's API client, so the sign-in check
 * reads the same `ApiError` from a screen's request as from its own, and a
 * session that ends sends the visitor to sign in once, however many requests
 * fail together.
 *
 * Node tier, as the platform client's own tests: `window` is a stub whose
 * `location.href` records each navigation the client asks for, with an
 * in-memory `localStorage` for the stores the client keeps.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { z } from 'zod'

/** The gateway's answer to a request whose session has ended. */
function sessionEnded() {
  return {
    ok: false,
    status: 401,
    statusText: 'Unauthorized',
    json: () =>
      Promise.resolve({
        type: 'urn:problem-type:session-not-found',
        title: 'Unauthorized',
        status: 401,
        detail: 'Session not found or expired',
      }),
  }
}

let navigations: string[] = []

/** A `Storage` that keeps its items in memory. */
function memoryStorage(): Storage {
  const items = new Map<string, string>()
  return {
    get length() {
      return items.size
    },
    clear: () => items.clear(),
    getItem: key => items.get(key) ?? null,
    key: index => [...items.keys()][index] ?? null,
    removeItem: key => {
      items.delete(key)
    },
    setItem: (key, value) => {
      items.set(key, value)
    },
  }
}

beforeEach(() => {
  vi.resetModules()
  navigations = []
  vi.stubGlobal(
    'fetch',
    vi.fn(() => Promise.resolve(sessionEnded()))
  )
  vi.stubGlobal('window', {
    localStorage: memoryStorage(),
    location: {
      pathname: '/devices/N-1',
      get href() {
        return navigations.at(-1) ?? ''
      },
      set href(to: string) {
        navigations.push(to)
      },
    },
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('a refused session', () => {
  it("is the sign-in check's error whichever request met it", async () => {
    const { fetchResource } = await import('../../shared/lib/api-client')
    const { isUnauthorizedError } = await import('./session')

    const screens = await fetchResource(
      '/devices/N-1/view-model',
      z.unknown()
    ).catch((error: unknown) => error)
    const own = await fetchResource('/auth/me', z.unknown()).catch(
      (error: unknown) => error
    )

    expect(isUnauthorizedError(screens)).toBe(true)
    expect(isUnauthorizedError(own)).toBe(true)
  })

  it('sends the visitor to sign in once, however many requests fail', async () => {
    const { fetchResource } = await import('../../shared/lib/api-client')

    await Promise.all(
      [
        '/devices/N-1/view-model',
        '/devices/N-1/environment-trends?hours=24',
        '/commissioning/N-1/checklist',
        // The sign-in check's own request leaves the move to the guard.
        '/auth/me',
      ].map(path => fetchResource(path, z.unknown()).catch(() => undefined))
    )

    expect(navigations).toEqual(['/login'])
  })
})
