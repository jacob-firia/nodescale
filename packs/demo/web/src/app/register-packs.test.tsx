// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The app composes its own packs, the environment sensor's and Zigbee's, then
 * the extra packs `@extra-web-packs` gives it, in order, and hands them how to
 * reach the gateway and who is signed in. A fixture module stands in for a repository's
 * extra packs.
 */
import { describe, expect, it, vi } from 'vitest'
import type { WebPack } from '@iot/web-platform'

import { environmentWebPack } from '@/app/device-registry'
import type { ExtraWebPackContext } from './extra-web-packs'

const seen = vi.hoisted(() => ({
  composed: [] as WebPack[],
  contexts: [] as ExtraWebPackContext[],
}))

const ACME: WebPack = { id: 'acme' }
const WIDGETS: WebPack = { id: 'widgets' }

vi.mock('@extra-web-packs', () => ({
  extraWebPacks: (context: ExtraWebPackContext) => {
    seen.contexts.push(context)
    return [ACME, WIDGETS]
  },
}))

vi.mock('@iot/web-platform', async importOriginal => ({
  ...(await importOriginal<typeof import('@iot/web-platform')>()),
  composeWebPack: (pack: WebPack) => {
    seen.composed.push(pack)
  },
}))

describe('register-packs', () => {
  // It imports the app module and the whole web platform cold, under jsdom: on a loaded
  // machine that alone has taken over 5 s, vitest's default.
  it('composes its own packs, then each extra pack once, in order, with the gateway it reaches', async () => {
    await import('./register-packs')

    expect(seen.composed.map(pack => pack.id)).toEqual([
      environmentWebPack.id,
      'zigbee',
      'acme',
      'widgets',
    ])
    expect(seen.composed[0]).toBe(environmentWebPack)
    expect(seen.composed.slice(2)).toEqual([ACME, WIDGETS])
    expect(seen.contexts).toHaveLength(1)
    expect(seen.contexts[0]?.apiBase()).toBe('/api')
  }, 30_000)

  it("follows the platform client's API base, as the console's own requests do", async () => {
    await import('./register-packs')
    const g = globalThis as { __API_BASE_URL__?: string }
    g.__API_BASE_URL__ = 'http://localhost:9100/api/v1'
    try {
      expect(seen.contexts[0]?.apiBase()).toBe('http://localhost:9100/api')
    } finally {
      delete g.__API_BASE_URL__
    }
  })
})
