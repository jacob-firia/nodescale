// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The embedding store: a console on its own has no prefix and is not
 * embedded; once a product declares its host page, API calls, reloads and
 * loadable paths go under the prefix. (A 401 inside a frame is
 * `api-client.test.ts`'s.)
 */
import { afterEach, describe, expect, it } from 'vitest'

import {
  resetEmbedding,
  setEmbedding,
  stripBasePath,
  useEmbeddingStore,
  withBasePath,
} from './embedding-store'
import { getApiBaseUrl } from '../../shared/lib/api-client'

afterEach(resetEmbedding)

describe('a console on its own', () => {
  it('is not embedded and has no prefix', () => {
    expect(useEmbeddingStore.getState()).toMatchObject({
      embedded: false,
      basePath: null,
    })
    expect(getApiBaseUrl()).toBe('/api/v1')
    expect(withBasePath('/')).toBe('/')
    expect(stripBasePath('/gw/abc/device/5')).toBeNull()
  })
})

describe('a console framed under a prefix', () => {
  it('puts the API, and every loadable path, under the prefix', () => {
    setEmbedding({ embedded: true, basePath: '/gw/abc' })
    expect(getApiBaseUrl()).toBe('/gw/abc/api/v1')
    expect(withBasePath('/')).toBe('/gw/abc/')
    expect(withBasePath('/api/v1/overlays/image?v=2')).toBe(
      '/gw/abc/api/v1/overlays/image?v=2'
    )
  })

  it('strips only its own prefix, whole segments only', () => {
    setEmbedding({ embedded: true, basePath: '/gw/abc' })
    expect(stripBasePath('/gw/abc/device/5')).toBe('/device/5')
    expect(stripBasePath('/gw/abc/')).toBe('/')
    expect(stripBasePath('/gw/abc')).toBe('/')
    expect(stripBasePath('/gw/abcd/device/5')).toBeNull()
    expect(stripBasePath('/dashboard')).toBeNull()
  })
})

describe('a console framed with no prefix', () => {
  it('is embedded, with the API at the root', () => {
    setEmbedding({ embedded: true, basePath: null })
    expect(useEmbeddingStore.getState().embedded).toBe(true)
    expect(getApiBaseUrl()).toBe('/api/v1')
    expect(withBasePath('/')).toBe('/')
  })
})
