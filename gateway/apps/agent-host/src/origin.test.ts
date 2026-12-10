// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * `/mcp` serves only the gateway's own Host and, from a browser, only its own
 * Origin, and refuses the rest before the token is read: a page on another
 * site that rebinds its name to the gateway's address gets a 403, and the
 * gateway is never asked about the key the browser sent.
 */
import { createServer, request, type Server } from 'node:http'
import type { AddressInfo } from 'node:net'
import { afterAll, beforeAll, beforeEach, describe, expect, it } from 'vitest'
import { EXCHANGE_PATH } from './exchange.js'
import { createHostHandler } from './handler.js'
import { allowedHosts, hostOf, refusal } from './origin.js'

describe('hostOf', () => {
  it.each([
    ['gw.local', 'gw.local'],
    ['GW.Local:8443', 'gw.local'],
    ['gw.local.', 'gw.local'],
    ['192.168.1.5:8000', '192.168.1.5'],
    ['[::1]:8000', '::1'],
    ['[fe80::1]', 'fe80::1'],
    ['', undefined],
    ['evil.example/mcp', undefined],
    ['user@gw.local', undefined],
    ['gw.local:notaport', undefined],
  ])('%j is %j', (authority, host) => {
    expect(hostOf(authority)).toBe(host)
  })
})

describe('allowedHosts', () => {
  it('reads comma-separated names and drops blanks', () => {
    expect(allowedHosts(' gw , gw.local,, ')).toEqual(['gw', 'gw.local'])
    expect(allowedHosts('')).toEqual([])
    expect(allowedHosts(undefined)).toEqual([])
  })
})

describe('refusal', () => {
  const allowed = ['gw', 'gw.local']
  it.each([
    ['localhost:8000', undefined],
    ['127.0.0.1:8000', undefined],
    ['[::1]:8000', undefined],
    ['192.168.1.5', undefined],
    ['gw.local:8443', undefined],
    ['GW', undefined],
    ['evil.example', 'host'],
    ['gw.local.evil.example', 'host'],
    [undefined, 'host'],
  ])('serves Host %j with no Origin: %j', (host, refused) => {
    expect(refusal(host, undefined, allowed)).toBe(refused)
  })

  it.each([
    ['gw.local:8443', 'https://gw.local:8443', undefined],
    ['192.168.1.5:8000', 'http://192.168.1.5:8000', undefined],
    ['192.168.1.5:8000', 'https://evil.example', 'origin'],
    ['gw.local', 'https://gw.local.evil.example', 'origin'],
    ['gw.local', 'null', 'origin'],
    ['gw.local', 'file://gw.local', 'origin'],
    ['gw.local', 'not a url', 'origin'],
  ])('with Host %j, Origin %j: %j', (host, origin, refused) => {
    expect(refusal(host, origin, allowed)).toBe(refused)
  })
})

describe('the agent host, by Host and Origin', () => {
  const exchanges: string[] = []
  const logs: string[] = []
  // A gateway that refuses every token, so a request that reaches it is a 401.
  const gateway = createServer((req, res) => {
    exchanges.push(new URL(req.url ?? '/', 'http://gw').pathname)
    res.writeHead(401, { 'content-type': 'application/json' })
    res.end(JSON.stringify({ status: 401, detail: 'unknown key' }))
  })
  let host: Server
  let port: number

  beforeAll(async () => {
    await new Promise<void>(resolve => gateway.listen(0, '127.0.0.1', resolve))
    const gatewayUrl = `http://127.0.0.1:${(gateway.address() as AddressInfo).port}`
    const handle = createHostHandler({
      gatewayUrl,
      allowedHosts: ['gw.local'],
      log: line => logs.push(line),
    })
    host = createServer((req, res) => void handle(req, res))
    await new Promise<void>(resolve => host.listen(0, '127.0.0.1', resolve))
    port = (host.address() as AddressInfo).port
  })
  afterAll(async () => {
    await new Promise(resolve => host.close(resolve))
    await new Promise(resolve => gateway.close(resolve))
  })
  beforeEach(() => {
    exchanges.length = 0
    logs.length = 0
  })

  /** POST /mcp with these headers (Host set by hand, as a rebound browser sends it). */
  const post = (headers: Record<string, string>) =>
    new Promise<{ status: number; body: string }>((resolve, reject) => {
      const req = request(
        {
          host: '127.0.0.1',
          port,
          path: '/mcp',
          method: 'POST',
          headers: {
            'content-type': 'application/json',
            authorization: 'Bearer a-key-the-browser-holds',
            ...headers,
          },
        },
        res => {
          let body = ''
          res.on('data', chunk => (body += chunk))
          res.on('end', () => resolve({ status: res.statusCode ?? 0, body }))
        }
      )
      req.on('error', reject)
      req.end('{}')
    })

  it('refuses a rebound name 403, and never sends the gateway the token', async () => {
    const response = await post({
      host: 'evil.example',
      origin: 'http://evil.example',
    })
    expect(response.status).toBe(403)
    expect(JSON.parse(response.body).detail).toContain(
      'AGENT_HOST_ALLOWED_HOSTS'
    )
    expect(exchanges).toEqual([])
    expect(logs.join('\n')).not.toContain('a-key-the-browser-holds')
  })

  it("refuses a page on another site that calls the gateway's address 403, before the token", async () => {
    const response = await post({
      host: `127.0.0.1:${port}`,
      origin: 'https://evil.example',
    })
    expect(response.status).toBe(403)
    expect(exchanges).toEqual([])
  })

  it.each([
    ['its address, with no Origin', () => ({ host: `127.0.0.1:${port}` })],
    [
      'an allowed name, from its own page',
      () => ({ host: 'gw.local:8443', origin: 'https://gw.local:8443' }),
    ],
  ])('reads the token for %s', async (_, headers) => {
    const response = await post(headers())
    expect(response.status).toBe(401)
    expect(exchanges).toEqual([EXCHANGE_PATH])
  })
})
