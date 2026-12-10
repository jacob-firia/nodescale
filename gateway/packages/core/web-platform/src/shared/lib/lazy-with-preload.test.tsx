// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * `lazyWithPreload` failure contract.
 *
 * These assertions are what makes it safe for `main.tsx` NOT to cancel Vite's
 * `vite:preloadError` event: a background prefetch failure is already swallowed
 * here, so the global listener isn't needed — and cancelling it would make Vite
 * resolve the import with `undefined`, turning a recoverable chunk-load error
 * into `Cannot read properties of undefined (reading 'XPage')` (a TypeError that
 * `isChunkLoadError` doesn't match, defeating the deploy-skew reload).
 */
import { describe, it, expect, vi } from 'vitest'
import type React from 'react'
import { lazyWithPreload } from './lazy-with-preload'

function Dummy(): React.ReactElement | null {
  return null
}

describe('lazyWithPreload', () => {
  it('preload() never rejects when the chunk fetch fails', async () => {
    const factory = vi
      .fn()
      .mockRejectedValue(
        new Error('Failed to fetch dynamically imported module: /assets/a.js')
      )
    const Component = lazyWithPreload(factory)

    await expect(Component.preload()).resolves.toBeUndefined()
  })

  it('retries after a failure instead of caching the rejection', async () => {
    const factory = vi
      .fn()
      .mockRejectedValueOnce(
        new Error('Failed to fetch dynamically imported module')
      )
      .mockResolvedValue({ default: Dummy })
    const Component = lazyWithPreload(factory)

    await Component.preload()
    await Component.preload()

    expect(factory).toHaveBeenCalledTimes(2)
  })

  it('memoizes a single in-flight import across repeated preloads', async () => {
    const factory = vi.fn().mockResolvedValue({ default: Dummy })
    const Component = lazyWithPreload(factory)

    await Promise.all([Component.preload(), Component.preload()])
    await Component.preload()

    expect(factory).toHaveBeenCalledTimes(1)
  })
})
