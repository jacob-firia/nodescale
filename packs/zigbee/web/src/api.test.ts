// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The API client against a stubbed fetch: where each call goes, what it sends,
 * and how a refusal reads.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'

import { createZigbeeApi, ZigbeeApiError } from './api'

const META = { requestId: 'r', timestamp: '2026-01-02T15:40:00Z' }

function answer(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  })
}

function stubFetch(response: Response) {
  const fetch = vi.fn(async () => response)
  vi.stubGlobal('fetch', fetch)
  return fetch
}

afterEach(() => vi.unstubAllGlobals())

describe('createZigbeeApi', () => {
  it('reads the devices under the base it is given', async () => {
    const fetch = stubFetch(answer(200, { meta: META, data: { devices: [] } }))
    const api = createZigbeeApi(() => '/console/api')
    expect(await api.devices()).toEqual([])
    expect(fetch).toHaveBeenCalledWith(
      '/console/api/v1/zigbee/devices',
      expect.objectContaining({ method: 'GET' })
    )
  })

  it('posts a device action with its body, the address escaped', async () => {
    const fetch = stubFetch(
      answer(200, { meta: META, data: { message: 'Force removed.' } })
    )
    const api = createZigbeeApi(() => '/api')
    expect(await api.remove('0x0011223344556602', true)).toEqual({
      message: 'Force removed.',
    })
    expect(fetch).toHaveBeenCalledWith(
      '/api/v1/zigbee/devices/0x0011223344556602/remove',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({ force: true }),
      })
    )
  })

  it("throws a refusal with the gateway's own words and status", async () => {
    stubFetch(
      answer(503, {
        title: 'Zigbee Unavailable',
        detail: 'No Zigbee broker is configured (ZIGBEE_MQTT_URL is not set).',
      })
    )
    const api = createZigbeeApi(() => '/api')
    const error = await api.network().catch((e: unknown) => e)
    expect(error).toBeInstanceOf(ZigbeeApiError)
    expect((error as ZigbeeApiError).status).toBe(503)
    expect((error as ZigbeeApiError).message).toMatch(/ZIGBEE_MQTT_URL/)
  })

  it('refuses an answer that does not match the schema', async () => {
    stubFetch(answer(200, { meta: META, data: { devices: [{ nope: 1 }] } }))
    await expect(createZigbeeApi(() => '/api').devices()).rejects.toThrow()
  })
})
