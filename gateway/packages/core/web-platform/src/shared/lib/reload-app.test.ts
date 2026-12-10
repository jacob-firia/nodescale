// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * reload-app — a reload that keeps the base path, plus stale-chunk (deploy-skew)
 * recovery.
 *
 * Vitest's `unit` project runs in `environment: 'node'` (vitest.config.ts), so
 * there is no `window`/`sessionStorage` — we stub them via vi.stubGlobal (same
 * pattern as api-client.test.ts). The real embedding store is driven through
 * `setEmbedding`.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { resetEmbedding, setEmbedding } from '../../app/stores/embedding-store'
import { attemptChunkReload, isChunkLoadError, reloadApp } from './reload-app'

const RELOAD_GUARD_KEY = 'vite-preload-reload-at'

function makeSessionStorageMock() {
  let store: Record<string, string> = {}
  return {
    getItem: (k: string) => store[k] ?? null,
    setItem: (k: string, v: string) => {
      store[k] = v
    },
    removeItem: (k: string) => {
      delete store[k]
    },
    clear: () => {
      store = {}
    },
  }
}

let reloadFn: ReturnType<typeof vi.fn>
let sessionStorageMock: ReturnType<typeof makeSessionStorageMock>

beforeEach(() => {
  reloadFn = vi.fn()
  sessionStorageMock = makeSessionStorageMock()
  vi.stubGlobal('sessionStorage', sessionStorageMock)
  vi.stubGlobal('window', {
    location: {
      href: '',
      pathname: '/dashboard',
      search: '',
      reload: reloadFn,
    },
  })
  resetEmbedding()
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('reloadApp', () => {
  it('reloads in place on a console on its own', () => {
    reloadApp()
    expect(reloadFn).toHaveBeenCalledTimes(1)
    expect(window.location.href).toBe('')
  })

  it('rebuilds the base path when the address has none', () => {
    setEmbedding({ embedded: true, basePath: '/gw/site-gw-1' })
    window.location.pathname = '/dashboard'
    window.location.search = '?frame=1&returnUrl=%2Fsite%2Fsite-a'
    reloadApp()
    expect(window.location.href).toBe(
      '/gw/site-gw-1/dashboard?frame=1&returnUrl=%2Fsite%2Fsite-a'
    )
    expect(reloadFn).not.toHaveBeenCalled()
  })

  it('does not double the base path when the address still carries it', () => {
    setEmbedding({ embedded: true, basePath: '/gw/site-gw-1' })
    window.location.pathname = '/gw/site-gw-1/dashboard'
    reloadApp()
    expect(window.location.href).toBe('/gw/site-gw-1/dashboard')
  })

  it('reloads in place in a frame with no base path', () => {
    setEmbedding({ embedded: true, basePath: null })
    reloadApp()
    expect(reloadFn).toHaveBeenCalledTimes(1)
  })
})

describe('attemptChunkReload', () => {
  it('reloads once and stamps the guard', () => {
    expect(attemptChunkReload()).toBe('reloading')
    expect(reloadFn).toHaveBeenCalledTimes(1)
    expect(sessionStorageMock.getItem(RELOAD_GUARD_KEY)).not.toBeNull()
  })

  it('blocks a second reload within the guard window (2x-fire / missing chunk)', () => {
    expect(attemptChunkReload()).toBe('reloading')
    expect(attemptChunkReload()).toBe('blocked')
    expect(reloadFn).toHaveBeenCalledTimes(1)
  })

  it('reloads again once the guard window has elapsed', () => {
    sessionStorageMock.setItem(RELOAD_GUARD_KEY, String(Date.now() - 20_000))
    expect(attemptChunkReload()).toBe('reloading')
    expect(reloadFn).toHaveBeenCalledTimes(1)
  })

  it('reloads once even when sessionStorage is unavailable', () => {
    vi.stubGlobal('sessionStorage', undefined)
    expect(attemptChunkReload()).toBe('reloading')
    expect(reloadFn).toHaveBeenCalledTimes(1)
  })
})

describe('isChunkLoadError', () => {
  it('matches ChunkLoadError by name', () => {
    const e = new Error('boom')
    e.name = 'ChunkLoadError'
    expect(isChunkLoadError(e)).toBe(true)
  })

  it.each([
    'Failed to fetch dynamically imported module: https://gw/assets/a.js',
    'error loading dynamically imported module',
    'Importing a module script failed.',
    'Unable to preload CSS for /assets/x.css',
  ])('matches Vite message variant: %s', msg => {
    expect(isChunkLoadError(new Error(msg))).toBe(true)
  })

  it('does not match a generic error', () => {
    expect(isChunkLoadError(new Error('something else broke'))).toBe(false)
  })

  it('returns false for non-Error values', () => {
    expect(isChunkLoadError('nope')).toBe(false)
    expect(isChunkLoadError(null)).toBe(false)
    expect(isChunkLoadError(undefined)).toBe(false)
  })
})
