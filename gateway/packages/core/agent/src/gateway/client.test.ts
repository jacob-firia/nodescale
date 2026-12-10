// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import { call, GatewayError, problemDetail } from './client.js'
import { httpGatewayTransport, MAX_REPLY_BYTES } from './http.js'

describe('gateway client', () => {
  it('unwraps the data envelope and raises the problem detail', async () => {
    const replies = [
      { status: 200, body: { data: { x: 1 } } },
      {
        status: 422,
        body: { detail: [{ msg: 'field required' }, { msg: 'too large' }] },
      },
    ]
    const t = { request: async () => replies.shift()! }
    await expect(
      call(t, 'g', { method: 'GET', path: '/api/v1/x' })
    ).resolves.toEqual({ x: 1 })
    const error = (await call(t, 'g', {
      method: 'GET',
      path: '/api/v1/x',
    }).catch((e: unknown) => e)) as GatewayError
    expect(error).toBeInstanceOf(GatewayError)
    expect(error.detail).toBe('field required; too large')
  })

  it('words an error from its problem detail, title or status', () => {
    expect(problemDetail({ title: 'Conflict', detail: 'busy' }, 409)).toBe(
      'busy'
    )
    expect(problemDetail({ title: 'Conflict' }, 409)).toBe('Conflict')
    expect(problemDetail(undefined, 502)).toBe('HTTP 502')
  })
})

describe('http transport', () => {
  const page =
    (body: string, type: string, status = 200) =>
    async () =>
      new Response(body, { status, headers: { 'content-type': type } })

  it("sends the gateway's headers and a JSON body", async () => {
    let seen: Request | undefined
    const t = httpGatewayTransport(
      { g: { baseUrl: 'http://gw.local:8000', headers: { cookie: 's=1' } } },
      {
        fetch: async (url, init) => (
          (seen = new Request(url, init)),
          new Response('{"data":1}', {
            headers: { 'content-type': 'application/json' },
          })
        ),
      }
    )
    await expect(
      t.request('g', { method: 'PUT', path: '/api/v1/y', body: { a: 1 } })
    ).resolves.toEqual({ status: 200, body: { data: 1 } })
    expect(seen?.url).toBe('http://gw.local:8000/api/v1/y')
    expect(seen?.headers.get('cookie')).toBe('s=1')
    expect(await seen?.json()).toEqual({ a: 1 })
  })

  it('refuses an HTML page', async () => {
    const html = httpGatewayTransport(
      { g: { baseUrl: 'http://x' } },
      { fetch: page('<html>', 'text/html; charset=utf-8') }
    )
    await expect(
      html.request('g', { method: 'GET', path: '/api/v1/x' })
    ).rejects.toThrow('HTML page')
  })

  const get = (reply: () => Promise<Response>) =>
    httpGatewayTransport(
      { g: { baseUrl: 'http://x' } },
      { fetch: reply }
    ).request('g', { method: 'GET', path: '/api/v1/x' })

  /** A body that never ends, counting the chunks it is asked for. */
  const endless = () => {
    const pulls = { count: 0 }
    const body = new ReadableStream<Uint8Array>({
      pull(controller) {
        pulls.count += 1
        controller.enqueue(new Uint8Array(64 * 1024).fill(0x20))
      },
    })
    return { body, pulls }
  }

  it('counts the reply cap in bytes, not characters', async () => {
    // "é" is two bytes in UTF-8: this reply is under the cap in characters and over it in bytes.
    const wide = `"${'é'.repeat(MAX_REPLY_BYTES / 2)}"`
    await expect(get(page(wide, 'application/json'))).rejects.toThrow(
      `over ${MAX_REPLY_BYTES} bytes`
    )
    const narrow = `"${'é'.repeat(MAX_REPLY_BYTES / 2 - 1)}"`
    await expect(get(page(narrow, 'application/json'))).resolves.toEqual({
      status: 200,
      body: 'é'.repeat(MAX_REPLY_BYTES / 2 - 1),
    })
  })

  it('refuses a reply whose declared length is over the cap without reading it', async () => {
    const { body, pulls } = endless()
    const reply = new Response(body, {
      headers: {
        'content-type': 'application/json',
        'content-length': String(MAX_REPLY_BYTES + 1),
      },
    })
    await expect(get(async () => reply)).rejects.toThrow(
      `over ${MAX_REPLY_BYTES} bytes`
    )
    expect(pulls.count).toBeLessThanOrEqual(1)
  })

  it('stops reading an undeclared reply at the cap', async () => {
    const { body, pulls } = endless()
    const reply = new Response(body, {
      headers: { 'content-type': 'application/json' },
    })
    await expect(get(async () => reply)).rejects.toThrow(
      `over ${MAX_REPLY_BYTES} bytes`
    )
    expect(pulls.count).toBeLessThanOrEqual(MAX_REPLY_BYTES / (64 * 1024) + 2)
  })
})

describe('single-gateway host', () => {
  it("takes the caller and their role from the gateway's /auth/me", async () => {
    const { singleGatewayHost } = await import('../hosts/single-gateway.js')
    const host = singleGatewayHost({
      baseUrl: 'http://gw.local',
      fetch: async () =>
        new Response(
          JSON.stringify({
            data: { username: 'vic', displayName: 'Vic', role: 'viewer' },
          }),
          {
            headers: { 'content-type': 'application/json' },
          }
        ),
    })
    await expect(host.identity.caller()).resolves.toEqual({
      subject: 'vic',
      kind: 'human',
      displayName: 'Vic',
      role: 'viewer',
    })
  })

  it('names a gateway with sign-in turned off "local"', async () => {
    const { singleGatewayHost } = await import('../hosts/single-gateway.js')
    const host = singleGatewayHost({
      baseUrl: 'http://gw.local',
      fetch: async () =>
        new Response('{"detail":"Not Found"}', {
          status: 404,
          headers: { 'content-type': 'application/json' },
        }),
    })
    await expect(host.identity.caller()).resolves.toEqual({
      subject: 'local',
      kind: 'human',
    })
  })
})
