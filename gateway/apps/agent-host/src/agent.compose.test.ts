// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The agent host in a running gateway stack, through caddy's /mcp: run by
 * deploy/tests/test_compose_base.sh --boot, which starts the stack and passes
 *
 *   AGENT_HOST_COMPOSE_URL       the stack's front door (caddy)
 *   AGENT_HOST_COMPOSE_USER      an owner's user name, and
 *   AGENT_HOST_COMPOSE_PASSWORD  password
 *   AGENT_HOST_COMPOSE_TOKENS    a file this writes each key and token it signed in with, one per
 *                                line, so the script can search gateway-server's log for them
 *
 * The agent signs in with the owner's own agent key, made on the stack the way
 * the console's Connect an Agent page makes it, so it acts as that person.
 *
 * Skipped without them.
 */

import { generateKeyPairSync, sign } from 'node:crypto'
import { appendFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { Client } from '@modelcontextprotocol/sdk/client/index.js'
import { StreamableHTTPClientTransport } from '@modelcontextprotocol/sdk/client/streamableHttp.js'

import { resolvedServer } from './plugin-template.testing.js'

const env = process.env
const url = env['AGENT_HOST_COMPOSE_URL']
const tokensFile = env['AGENT_HOST_COMPOSE_TOKENS']

function remember(token: string): string {
  if (tokensFile) appendFileSync(tokensFile, `${token}\n`)
  return token
}

async function signIn(): Promise<string> {
  const response = await fetch(`${url}/api/v1/auth/login`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({
      username: env['AGENT_HOST_COMPOSE_USER'],
      password: env['AGENT_HOST_COMPOSE_PASSWORD'],
    }),
  })
  expect(response.status).toBe(200)
  const cookie = /session=[^;]+/.exec(
    response.headers.get('set-cookie') ?? ''
  )?.[0]
  if (!cookie) throw new Error('the sign-in set no session cookie')
  return cookie
}

/** Turn off the signed-in person's agent key; its sessions end at once. */
async function turnOff(cookie: string, jti: string): Promise<Response> {
  return fetch(`${url}/api/v1/me/agent-key?jti=${encodeURIComponent(jti)}`, {
    method: 'DELETE',
    headers: { cookie },
  })
}

/**
 * A new agent key for the signed-in person, capped at *cap*. A person holds one
 * key at a time, so a working one is turned off first.
 */
async function makeKey(
  cookie: string,
  cap: 'viewer' | 'operator' = 'viewer'
): Promise<{ token: string; jti: string }> {
  const mine = await fetch(`${url}/api/v1/me/agent-key`, {
    headers: { cookie },
  })
  expect(mine.status).toBe(200)
  const current = (
    (await mine.json()) as {
      data: { jti: string; state: string } | null
    }
  ).data
  if (current?.state === 'active')
    expect((await turnOff(cookie, current.jti)).status).toBe(200)
  const response = await fetch(`${url}/api/v1/me/agent-key`, {
    method: 'POST',
    headers: { 'content-type': 'application/json', cookie },
    body: JSON.stringify({ cap }),
  })
  expect(response.status).toBe(201)
  const { data } = (await response.json()) as {
    data: { token: string; jti: string }
  }
  remember(data.token)
  return data
}

async function connect(token: string): Promise<Client> {
  const client = new Client({ name: 'compose-check', version: '0.0.0' })
  const transport = new StreamableHTTPClientTransport(new URL(`${url}/mcp`), {
    requestInit: { headers: { authorization: `Bearer ${token}` } },
  })
  await client.connect(transport as Parameters<Client['connect']>[0])
  return client
}

function postMcp(token?: string): Promise<Response> {
  return fetch(`${url}/mcp`, {
    method: 'POST',
    headers: {
      'content-type': 'application/json',
      accept: 'application/json, text/event-stream',
      ...(token ? { authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/list' }),
  })
}

/** A token shaped like a cloud's, signed by a key this gateway has never been told to trust. */
function outsideToken(): string {
  const { privateKey } = generateKeyPairSync('ed25519')
  const b64 = (value: unknown) =>
    Buffer.from(JSON.stringify(value)).toString('base64url')
  const now = Math.floor(Date.now() / 1000)
  const input = `${b64({ alg: 'EdDSA', kid: 'dev-2026-08', typ: 'JWT' })}.${b64(
    {
      iss: 'example-cloud',
      aud: 'any-gateway',
      sub: 'agent:outside',
      jti: `outside-${now}`,
      iat: now,
      exp: now + 600,
      purpose: 'mcp',
      kind: 'agent',
      role: 'viewer',
    }
  )}`
  return remember(
    `${input}.${sign(null, Buffer.from(input), privateKey).toString('base64url')}`
  )
}

describe.skipIf(!url)('the agent host in the gateway stack', () => {
  it("signs an agent in with its person's key, lists every verb and reads the site with units", async () => {
    const { token } = await makeKey(await signIn())
    const client = await connect(token)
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
      // A stack that has just started has nodes that have not reported yet:
      // wait for the first reading with its unit.
      let text = ''
      const deadline = Date.now() + 90_000
      while (!text.includes('°C') && Date.now() < deadline) {
        const result = await client.callTool({
          name: 'nodes',
          arguments: { limit: 200 },
        })
        expect(result.isError).toBeFalsy()
        text = JSON.stringify(result.structuredContent)
        if (!text.includes('°C')) await new Promise(r => setTimeout(r, 3_000))
      }
      expect(text).toContain('°C')
    } finally {
      await client.close()
    }
  })

  it('refuses no token, a token from an issuer the gateway does not trust, and a key turned off', async () => {
    const none = await postMcp()
    expect(none.status).toBe(401)
    expect(none.headers.get('www-authenticate')).toBe('Bearer')

    const outside = await postMcp(outsideToken())
    expect(outside.status).toBe(401)
    expect(outside.headers.get('www-authenticate')).toMatch(/invalid_token/)

    const cookie = await signIn()
    const { token, jti } = await makeKey(cookie)
    expect((await postMcp(token)).status).toBe(200)
    expect((await turnOff(cookie, jti)).status).toBe(200)
    expect((await postMcp(token)).status).toBe(401)
  })

  it("refuses a viewer-capped key's every write with the gateway's 403", async () => {
    const client = await connect((await makeKey(await signIn())).token)
    try {
      const node = (await firstNodes(client))[0]?.id
      expect(node).toBeDefined()
      const writes: [string, Record<string, unknown>][] = [
        ['set', { nodes: [node], values: { envsns: { sample_interval: 30 } } }],
        ['invoke', { operation: 'identify', nodes: [node] }],
        ['invoke', { operation: 'rename', nodes: [node], args: { name: 'X' } }],
      ]
      for (const [name, args] of writes) {
        const out = await call(client, name, args)
        expect(out.notDone, `${name} ${JSON.stringify(args)}`).toHaveLength(1)
        expect(out.notDone[0]?.reason, name).toMatch(/^403\b/)
      }
    } finally {
      await client.close()
    }
  })

  it('takes a node to in service with an operator-capped key, and every change names its person via agent', async () => {
    const cookie = await signIn()
    const actor = `${env['AGENT_HOST_COMPOSE_USER']} via agent`
    const client = await connect((await makeKey(cookie, 'operator')).token)
    let id = ''
    try {
      const waiting = (
        await firstNodes(client, { needsCommissioning: true })
      ).filter(n => n.online)
      const node = waiting[0]
      expect(node, 'an online node not yet in service').toBeDefined()
      id = node!.id
      expect(node!.checklist.missing).toEqual([
        { item: 'Name', state: 'missing' },
        {
          item: 'Sample interval',
          state: 'missing',
          featureSet: 'envsns',
          property: 'sample_interval',
        },
        // The environment sensor's flag moves no hardware, so the gateway lets an agent set it.
        { item: 'In service', state: 'missing', action: 'put-in-service' },
      ])

      expect(
        (await call(client, 'invoke', { operation: 'identify', nodes: [id] }))
          .notDone
      ).toEqual([])
      const unnamed = await client.callTool({
        name: 'invoke',
        arguments: { operation: 'rename', nodes: [id] },
      })
      // The host is stateless, so it cannot ask the person: the agent is told to.
      expect(unnamed.isError).toBe(true)
      expect(JSON.stringify(unnamed.content)).toMatch(/Ask the person for name/)
      const name = `Agent bench ${Date.now() % 1_000_000}`
      expect(
        (
          await call(client, 'invoke', {
            operation: 'rename',
            nodes: [id],
            args: { name },
          })
        ).notDone
      ).toEqual([])
      expect(
        (
          await call(client, 'set', {
            nodes: [id],
            values: { envsns: { sample_interval: 30 } },
          })
        ).notDone
      ).toEqual([])

      const pending = await call(client, 'landed', {
        nodes: [id],
        featureSet: 'envsns',
        property: 'sample_interval',
      })
      expect(pending.notLanded.map(e => e.state)).toEqual(['pending'])
      let landedOut = pending
      const deadline = Date.now() + 90_000
      while (landedOut.notLanded.length > 0 && Date.now() < deadline) {
        await new Promise(r => setTimeout(r, 3_000))
        landedOut = await call(client, 'landed', {
          nodes: [id],
          featureSet: 'envsns',
          property: 'sample_interval',
        })
      }
      expect(landedOut.landed.map(e => e.state)).toEqual(['landed'])

      const ready = (await firstNodes(client, { ids: [id] }))[0]
      expect(ready?.checklist.missing).toEqual([
        { item: 'In service', state: 'missing', action: 'put-in-service' },
      ])
      expect(
        (
          await call(client, 'invoke', {
            operation: 'put-in-service',
            nodes: [id],
          })
        ).notDone
      ).toEqual([])

      const after = (await firstNodes(client, { ids: [id] }))[0]
      expect(after?.name).toBe(name)
      expect(after?.checklist).toEqual({ complete: true, missing: [] })
      await call(client, 'invoke', {
        operation: 'identify',
        nodes: [id],
        args: { active: false },
      })
    } finally {
      await client.close()
    }

    // A write, an identify and a rename are device events on the node, each
    // naming who asked; the command ring holds only commands with a lifecycle.
    const facts = await fetch(`${url}/api/v1/facts/snapshot`, {
      headers: { cookie },
    })
    const snapshot = (await facts.json()) as {
      data: { nodes: { nodeId: string; deviceId: string }[] }
    }
    const device = snapshot.data.nodes.find(n => n.nodeId === id)?.deviceId
    expect(device).toBeTruthy()
    const events = await fetch(
      `${url}/api/v1/devices/${encodeURIComponent(device!)}/events?sourceKind=operator`,
      { headers: { cookie } }
    )
    expect(events.status).toBe(200)
    const { data } = (await events.json()) as {
      data: {
        items: { sourceActor: string | null; sourceSubsystem: string }[]
      }
    }
    const agents = data.items.filter(i => i.sourceActor === actor)
    expect(agents.map(i => i.sourceSubsystem)).toEqual(
      expect.arrayContaining(['operator.agent', 'operator.identify'])
    )
    // Follow-up events the gateway records itself (a value confirmed by the
    // node) carry no actor; none names anyone but the agent.
    const actors = new Set(data.items.map(i => i.sourceActor).filter(Boolean))
    expect([...actors]).toEqual([actor])
  })

  it("connects a client built from the agent plugin's template, given the gateway's URL and a key", async () => {
    const { token } = await makeKey(await signIn())
    const server = resolvedServer('nodescale', {
      gateway_url: `${url}/mcp`,
      agent_token: token,
    })
    const client = new Client({ name: 'plugin-template', version: '0.0.0' })
    const transport = new StreamableHTTPClientTransport(server.url, {
      requestInit: { headers: server.headers },
    })
    await client.connect(transport as Parameters<Client['connect']>[0])
    try {
      const names = (await client.listTools()).tools.map(t => t.name)
      expect(names).toEqual(expect.arrayContaining(['start', 'nodes']))
      const start = await client.callTool({ name: 'start', arguments: {} })
      expect(start.isError).toBeFalsy()
    } finally {
      await client.close()
    }
  })
})

interface NodeOut {
  id: string
  name: string
  online: boolean
  checklist: {
    complete: boolean
    missing: {
      item: string
      state: string
      featureSet?: string
      property?: string
      action?: string
    }[]
  }
}

interface ToolOut {
  notDone: { node: string; reason: string }[]
  notLanded: { state: string }[]
  landed: { state: string }[]
  nodes: NodeOut[]
}

async function call(
  client: Client,
  name: string,
  args: Record<string, unknown>
): Promise<ToolOut> {
  const result = await client.callTool({ name, arguments: args })
  if (result.isError)
    throw new Error(`${name} failed: ${JSON.stringify(result.content)}`)
  return result.structuredContent as unknown as ToolOut
}

async function firstNodes(
  client: Client,
  filter: Record<string, unknown> = {}
): Promise<NodeOut[]> {
  return (await call(client, 'nodes', { limit: 200, ...filter })).nodes
}
