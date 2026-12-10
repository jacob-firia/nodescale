// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The host against a real gateway-server on the mock fleet: a token a trusted
 * cloud signs signs an agent in, reads the demo site with units, and stops
 * working the moment its key is revoked. (The integration gateway runs with
 * sign-in off, so it has no person whose agent key could be used, and its own
 * routes take any caller as an owner; a person's key, and that the gateway
 * sees only the session, are the compose test's to prove, against a real
 * sign-in.)
 */

import { createPrivateKey, sign } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { createServer, type Server } from 'node:http'
import type { AddressInfo } from 'node:net'
import { resolve } from 'node:path'
import { afterAll, beforeAll, describe, expect, inject, it } from 'vitest'
import { Client } from '@modelcontextprotocol/sdk/client/index.js'
import { StreamableHTTPClientTransport } from '@modelcontextprotocol/sdk/client/streamableHttp.js'
import { createHostHandler } from './handler.js'
import type {} from './it-cloud.testing.js'

const gatewayUrl = `http://127.0.0.1:${readFileSync(resolve(process.cwd(), '.agent-host-it-server-port'), 'utf8').trim()}`

const cloud = inject('agentHostItCloud')
let issued = 0

/** An agent token the test cloud signs with the key at *index*, as a cloud the gateway trusts mints them. */
function cloudToken(index: number, role: 'viewer' | 'operator'): string {
  const key = cloud.keys[index]
  if (!key) throw new Error(`the test cloud has no key ${index}`)
  const b64 = (value: unknown) =>
    Buffer.from(JSON.stringify(value)).toString('base64url')
  const now = Math.floor(Date.now() / 1000)
  issued += 1
  const input = `${b64({ alg: 'EdDSA', kid: key.kid, typ: 'JWT' })}.${b64({
    iss: cloud.issuer,
    aud: cloud.audience,
    sub: 'agent:agent-host-it',
    jti: `agent-host-it-${now}-${issued}`,
    iat: now,
    exp: now + 600,
    purpose: 'mcp',
    kind: 'agent',
    role,
  })}`
  const signature = sign(
    null,
    Buffer.from(input),
    createPrivateKey(key.privateKeyPem)
  )
  return `${input}.${signature.toString('base64url')}`
}

async function connect(url: string, token: string): Promise<Client> {
  const client = new Client({ name: 'agent-host-it', version: '0.0.0' })
  const transport = new StreamableHTTPClientTransport(new URL(`${url}/mcp`), {
    requestInit: { headers: { authorization: `Bearer ${token}` } },
  })
  await client.connect(transport as Parameters<Client['connect']>[0])
  return client
}

describe('the agent host on a real gateway', () => {
  let host: Server
  let hostUrl: string

  beforeAll(async () => {
    const handle = createHostHandler({ gatewayUrl })
    host = createServer((req, res) => void handle(req, res))
    await new Promise<void>(done => host.listen(0, '127.0.0.1', done))
    hostUrl = `http://127.0.0.1:${(host.address() as AddressInfo).port}`
  })
  afterAll(async () => {
    await new Promise(done => host.close(done))
  })

  it("signs in with a trusted cloud's token, lists every verb and reads the demo nodes with units", async () => {
    const token = cloudToken(0, 'viewer')
    const client = await connect(hostUrl, token)
    try {
      const names = (await client.listTools()).tools.map(t => t.name)
      expect(names).toEqual([
        'start',
        'guide',
        'nodes',
        'landed',
        'alarms',
        'set',
        'invoke',
        'history',
      ])
      const result = await client.callTool({
        name: 'nodes',
        arguments: { limit: 200 },
      })
      expect(result.isError).toBeFalsy()
      expect(JSON.stringify(result.structuredContent)).toContain('°C')
    } finally {
      await client.close()
    }
  })

  it('refuses the token once the key that signed it is revoked', async () => {
    const token = cloudToken(1, 'viewer')
    const before = await fetch(`${hostUrl}/mcp`, {
      method: 'POST',
      headers: {
        authorization: `Bearer ${token}`,
        'content-type': 'application/json',
        accept: 'application/json, text/event-stream',
      },
      body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/list' }),
    })
    expect(before.status).not.toBe(401)
    expect(
      (
        await fetch(`${gatewayUrl}/api/v1/agent-tokens/revoke-key`, {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify({ kid: cloud.keys[1]?.kid }),
        })
      ).status
    ).toBe(200)
    const after = await fetch(`${hostUrl}/mcp`, {
      method: 'POST',
      headers: {
        authorization: `Bearer ${token}`,
        'content-type': 'application/json',
      },
      body: '{}',
    })
    expect(after.status).toBe(401)
    expect(after.headers.get('www-authenticate')).toMatch(/invalid_token/)
  })
})
