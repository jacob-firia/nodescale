// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { createServer, type IncomingHttpHeaders, type Server } from 'node:http'
import type { AddressInfo } from 'node:net'
import {
  afterAll,
  beforeAll,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from 'vitest'
import { Client } from '@modelcontextprotocol/sdk/client/index.js'
import { StreamableHTTPClientTransport } from '@modelcontextprotocol/sdk/client/streamableHttp.js'
import { frameworkTopics } from '@iot/agent-core'
import { createHostHandler } from './handler.js'
import { bearerToken, EXCHANGE_PATH } from './exchange.js'

// Counts how often the host reads the framework's guide; it still reads the real files.
vi.mock('@iot/agent-core', async importOriginal => {
  const core = await importOriginal<typeof import('@iot/agent-core')>()
  return { ...core, frameworkTopics: vi.fn(core.frameworkTopics) }
})

const PACKS_PATH = '/api/v1/facts/packs'

const GOOD = 'good-token'
const ROLELESS = 'roleless-token'
const SESSION = 'derived-session-id'

interface Seen {
  readonly method: string
  readonly path: string
  readonly headers: IncomingHttpHeaders
}

/** A gateway that knows one token, and records every request it is sent. */
function fakeGateway(seen: Seen[]): Server {
  return createServer((req, res) => {
    const path = new URL(req.url ?? '/', 'http://gw').pathname
    seen.push({ method: req.method ?? '', path, headers: req.headers })
    const json = (status: number, body: unknown) => {
      res.writeHead(status, { 'content-type': 'application/json' })
      res.end(JSON.stringify(body))
    }
    if (path === EXCHANGE_PATH) {
      if (req.headers.authorization === `Bearer ${GOOD}`) {
        json(200, { data: { sessionId: SESSION, role: 'viewer' } })
      } else if (req.headers.authorization === `Bearer ${ROLELESS}`) {
        json(200, { data: { sessionId: SESSION } })
      } else if (req.headers.authorization === 'Bearer outside-token') {
        json(401, {
          status: 401,
          detail:
            'unknown signing key \'dev\' — this gateway trusts: "agent-1"',
        })
      } else {
        json(401, { status: 401, detail: 'this agent token has been revoked' })
      }
      return
    }
    if (req.headers.cookie !== `session=${SESSION}`) {
      json(401, { status: 401, detail: 'no session' })
      return
    }
    if (path === '/api/v1/auth/me') {
      json(200, { data: { username: 'agent:test', role: 'viewer' } })
      return
    }
    json(404, { status: 404, detail: 'not here' })
  })
}

async function listen(server: Server): Promise<string> {
  await new Promise<void>(resolve => server.listen(0, '127.0.0.1', resolve))
  return `http://127.0.0.1:${(server.address() as AddressInfo).port}`
}

describe('the agent host', () => {
  const seen: Seen[] = []
  const logs: string[] = []
  const gateway = fakeGateway(seen)
  let host: Server
  let hostUrl: string
  let gatewayBase: string

  beforeAll(async () => {
    const gatewayUrl = await listen(gateway)
    gatewayBase = gatewayUrl
    const handle = createHostHandler({
      gatewayUrl,
      log: line => logs.push(line),
    })
    host = createServer((req, res) => void handle(req, res))
    hostUrl = await listen(host)
  })
  afterAll(async () => {
    await new Promise(resolve => host.close(resolve))
    await new Promise(resolve => gateway.close(resolve))
  })
  beforeEach(() => {
    seen.length = 0
    logs.length = 0
  })

  const post = (headers: Record<string, string> = {}) =>
    fetch(`${hostUrl}/mcp`, {
      method: 'POST',
      headers: {
        'content-type': 'application/json',
        accept: 'application/json, text/event-stream',
        ...headers,
      },
      body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/list' }),
    })

  it('answers a request with no token 401, with a plain Bearer challenge, and asks the gateway nothing', async () => {
    const response = await post()
    expect(response.status).toBe(401)
    expect(response.headers.get('www-authenticate')).toBe('Bearer')
    expect(seen).toEqual([])
  })

  it('answers a token the gateway refuses 401 invalid_token, and logs no token', async () => {
    const response = await post({ authorization: 'Bearer revoked-token' })
    expect(response.status).toBe(401)
    expect(response.headers.get('www-authenticate')).toMatch(
      /^Bearer error="invalid_token"/
    )
    expect(seen.map(s => s.path)).toEqual([EXCHANGE_PATH])
    expect(logs.join('\n')).toContain('revoked')
    expect(logs.join('\n')).not.toContain('revoked-token')
  })

  it('still answers 401 when the gateway words its refusal with characters no header may carry', async () => {
    const response = await post({ authorization: 'Bearer outside-token' })
    expect(response.status).toBe(401)
    expect(response.headers.get('www-authenticate')).toBe(
      `Bearer error="invalid_token", error_description="unknown signing key 'dev' this gateway trusts: agent-1"`
    )
    const body = (await response.json()) as { detail: string }
    expect(body.detail).toContain('—')
  })

  it('signs in with the session alone: the host needs no role from the exchange', async () => {
    const response = await post({ authorization: `Bearer ${ROLELESS}` })
    await response.text()
    expect(response.status).toBe(200)
    expect(seen.map(s => s.path)).toContain(EXCHANGE_PATH)
  })

  it('answers 503 when the gateway cannot be reached', async () => {
    const handle = createHostHandler({ gatewayUrl: 'http://127.0.0.1:1' })
    const down = createServer((req, res) => void handle(req, res))
    const url = await listen(down)
    try {
      const response = await fetch(`${url}/mcp`, {
        method: 'POST',
        headers: {
          authorization: `Bearer ${GOOD}`,
          'content-type': 'application/json',
        },
        body: '{}',
      })
      expect(response.status).toBe(503)
    } finally {
      await new Promise(resolve => down.close(resolve))
    }
  })

  const connect = async (url: string): Promise<Client> => {
    const client = new Client({ name: 'test', version: '0.0.0' })
    const transport = new StreamableHTTPClientTransport(new URL(`${url}/mcp`), {
      requestInit: { headers: { authorization: `Bearer ${GOOD}` } },
    })
    await client.connect(transport as Parameters<Client['connect']>[0])
    return client
  }

  it('serves every verb, and calls the gateway with the session, never the token', async () => {
    const client = await connect(hostUrl)
    try {
      const names = (await client.listTools()).tools.map(t => t.name)
      expect(names).toContain('nodes')
      expect(names).toContain('set')
      expect(names).toContain('invoke')
    } finally {
      await client.close()
    }
    const exchanges = seen.filter(s => s.path === EXCHANGE_PATH)
    const others = seen.filter(s => s.path !== EXCHANGE_PATH)
    expect(exchanges.length).toBeGreaterThan(0)
    expect(others.length).toBeGreaterThan(0)
    for (const request of others) {
      expect(request.headers.authorization).toBeUndefined()
      expect(request.headers.cookie).toBe(`session=${SESSION}`)
      expect(JSON.stringify(request.headers)).not.toContain(GOOD)
    }
  })

  it('reads the guide once, and asks for the packs only to answer initialize', async () => {
    vi.mocked(frameworkTopics).mockClear()
    const handle = createHostHandler({ gatewayUrl: gatewayBase })
    const own = createServer((req, res) => void handle(req, res))
    const url = await listen(own)
    try {
      const client = await connect(url)
      const afterInitialize = seen.length
      try {
        await client.listTools()
        const read = await client.callTool({
          name: 'guide',
          arguments: { topic: 'alarms' },
        })
        expect(read.isError).toBeFalsy()
      } finally {
        await client.close()
      }
      const packs = seen.map(s => s.path === PACKS_PATH)
      expect(packs.slice(0, afterInitialize)).toContain(true)
      expect(packs.slice(afterInitialize)).not.toContain(true)
      // Initialize, its notification, tools/list and tools/call each built a server.
      expect(frameworkTopics).toHaveBeenCalledTimes(1)
    } finally {
      await new Promise(resolve => own.close(resolve))
    }
  })

  it('answers its health check without a token, and anything else 404', async () => {
    expect((await fetch(`${hostUrl}/healthz`)).status).toBe(200)
    expect((await fetch(`${hostUrl}/api/v1/nodes`)).status).toBe(404)
    expect(seen).toEqual([])
  })
})

describe('bearerToken', () => {
  it.each([
    [undefined, undefined],
    ['', undefined],
    ['Basic abc', undefined],
    ['Bearer', undefined],
    ['Bearer abc', 'abc'],
    ['bearer  abc ', 'abc'],
  ])('%j gives %j', (header, token) => {
    expect(bearerToken(header)).toBe(token)
  })
})
