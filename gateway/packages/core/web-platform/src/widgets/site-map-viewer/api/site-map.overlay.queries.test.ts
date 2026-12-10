// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The overlay image's URL, in a console framed under a base path and on the
 * gateway itself.
 *
 * The gateway hands out a root path for the image. An `<img>` loads it, not the
 * API client, so the path must already carry the base path when it reaches the
 * store: without it, a framed viewer's browser asks the host page's server for
 * the image, gets a 404, and the site map shows no overlay.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'

import {
  resetEmbedding,
  setEmbedding,
} from '../../../app/stores/embedding-store'
import { fetchCurrentOverlay, uploadOverlay } from './site-map.overlay.queries'

const IMAGE_PATH = '/api/v1/overlays/image?v=7'

function jsonResponse(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'Content-Type': 'application/json' },
  })
}

const SAVED_OVERLAY = {
  meta: {
    apiVersion: 'v1',
    requestId: 'req-1',
    timestamp: '2026-10-27T18:00:00Z',
  },
  data: {
    overlays: [
      {
        active: true,
        bounds: { x1: -40.03, y1: 40.09, x2: -40.01, y2: 40.11 },
        health: 'ok',
        id: '7',
        lastUpdated: '2026-10-27T18:00:00Z',
        name: 'site plan',
        nodesAffected: 0,
        opacity: 0.6,
        rotation: 0,
        url: IMAGE_PATH,
      },
    ],
    totalCount: 1,
  },
}

let fetchMock: ReturnType<typeof vi.fn>

function framed() {
  setEmbedding({ embedded: true, basePath: '/gw/site-b-768d' })
}

beforeEach(() => {
  resetEmbedding()
  fetchMock = vi.fn()
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  vi.unstubAllGlobals()
  resetEmbedding()
})

describe('fetchCurrentOverlay', () => {
  it('loads the image under the base path when the console is framed', async () => {
    framed()
    fetchMock.mockResolvedValue(jsonResponse(SAVED_OVERLAY))

    const overlay = await fetchCurrentOverlay()

    expect(overlay?.url).toBe(`/gw/site-b-768d${IMAGE_PATH}`)
  })

  it('loads the image from the gateway as given when the page runs on it', async () => {
    fetchMock.mockResolvedValue(jsonResponse(SAVED_OVERLAY))

    const overlay = await fetchCurrentOverlay()

    expect(overlay?.url).toBe(IMAGE_PATH)
  })
})

describe('uploadOverlay', () => {
  const file = new File(['png'], 'plan.png', { type: 'image/png' })
  const bounds: [[number, number], [number, number]] = [
    [40.09, -40.03],
    [40.11, -40.01],
  ]

  it('returns an image URL that loads under the base path when framed', async () => {
    framed()
    fetchMock.mockResolvedValue(
      jsonResponse({ data: { url: IMAGE_PATH, id: '8' } })
    )

    const result = await uploadOverlay(file, bounds, 60)

    expect(fetchMock.mock.calls[0]?.[0]).toBe(
      '/gw/site-b-768d/api/v1/overlays'
    )
    expect(result).toEqual({
      url: `/gw/site-b-768d${IMAGE_PATH}`,
      id: '8',
    })
  })

  it('returns the gateway path unchanged on the gateway itself', async () => {
    fetchMock.mockResolvedValue(
      jsonResponse({ data: { url: IMAGE_PATH, id: '8' } })
    )

    const result = await uploadOverlay(file, bounds, 60)

    expect(result).toEqual({ url: IMAGE_PATH, id: '8' })
  })
})
