// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A cancelled fetch is not an outage.
 *
 * TanStack Query aborts a query's request when the component that asked for it
 * unmounts, so leaving a page mid-load rejects every request in flight with an
 * `AbortError`. The backend-health store marks the backend down after three
 * consecutive failures, and the console's outage handling then takes over, so
 * counting those cancellations as failures sent a signed-in phone user to the
 * outage page and then to sign-in. These tests run the real store (not a mock):
 * cancelled requests leave it healthy, while requests that time out and network
 * errors still count.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { z } from 'zod'

vi.mock('../../app/stores/auth-store', () => ({
  useAuthStore: { getState: () => ({ clearUser: vi.fn() }) },
}))

type Client = typeof import('./api-client')
type Health = typeof import('../../app/stores/backend-health-store')

const mockFetch = vi.fn()
let client: Client
let health: Health['useBackendHealthStore']

const aborted = (): Error =>
  new DOMException('The operation was aborted.', 'AbortError')
const timedOut = (): Error =>
  new DOMException('The operation timed out.', 'TimeoutError')

beforeEach(async () => {
  vi.resetModules()
  mockFetch.mockReset()
  vi.stubGlobal('fetch', mockFetch)
  // The store persists its heartbeat stamp, so the window needs a storage.
  const stored = new Map<string, string>()
  vi.stubGlobal('window', {
    location: { href: '', pathname: '/devices' },
    localStorage: {
      getItem: (k: string) => stored.get(k) ?? null,
      setItem: (k: string, v: string) => void stored.set(k, v),
      removeItem: (k: string) => void stored.delete(k),
    },
  })
  client = await import('./api-client')
  health = (await import('../../app/stores/backend-health-store'))
    .useBackendHealthStore
  health.setState({
    isBackendDown: false,
    downSince: null,
    failureCount: 0,
    redirecting: false,
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
})

const get = () => client.fetchResource('/devices', z.unknown())

describe('a cancelled fetch is not an outage', () => {
  it('leaves the backend healthy after three cancelled requests', async () => {
    mockFetch.mockRejectedValue(aborted())
    for (let i = 0; i < 3; i++) {
      await expect(get()).rejects.toMatchObject({ name: 'AbortError' })
    }
    expect(health.getState().isBackendDown).toBe(false)
    expect(health.getState().failureCount).toBe(0)
  })

  it('marks the backend down after three requests that time out', async () => {
    mockFetch.mockRejectedValue(timedOut())
    for (let i = 0; i < 3; i++) {
      await expect(get()).rejects.toMatchObject({ name: 'TimeoutError' })
    }
    expect(health.getState().isBackendDown).toBe(true)
    expect(health.getState().failureCount).toBe(3)
  })

  it('still records a network error as a failure', async () => {
    mockFetch.mockRejectedValue(new TypeError('Failed to fetch'))
    await expect(get()).rejects.toBeInstanceOf(TypeError)
    expect(health.getState().failureCount).toBe(1)
    expect(health.getState().isBackendDown).toBe(false)
  })

  it('does not reset the failure count when a request is cancelled', async () => {
    mockFetch.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    mockFetch.mockRejectedValueOnce(aborted())
    await expect(get()).rejects.toBeInstanceOf(TypeError)
    await expect(get()).rejects.toMatchObject({ name: 'AbortError' })
    expect(health.getState().failureCount).toBe(1)
  })

  // Every function in the client that calls fetch handles its rejection the
  // same way.
  const callers: Array<[string, () => Promise<unknown>]> = [
    ['fetchResource', () => client.fetchResource('/x', z.unknown())],
    ['fetchList', () => client.fetchList('/x', z.unknown())],
    ['mutateResource', () => client.mutateResource('/x', 'POST', z.unknown())],
    ['deleteVoidResource', () => client.deleteVoidResource('/x')],
    ['postEmpty', () => client.postEmpty('/x')],
    ['downloadFile', () => client.downloadFile('/x')],
  ]
  it.each(callers)('%s counts a network error but not a cancellation', async (_name, call) => {
    mockFetch.mockRejectedValueOnce(aborted())
    await expect(call()).rejects.toMatchObject({ name: 'AbortError' })
    expect(health.getState().failureCount).toBe(0)
    mockFetch.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    await expect(call()).rejects.toBeInstanceOf(TypeError)
    expect(health.getState().failureCount).toBe(1)
  })
})
