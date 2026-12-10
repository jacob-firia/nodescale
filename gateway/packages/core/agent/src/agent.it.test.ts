// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The agent core against a real gateway-server running the reference
 * application's mock fleet (booted by vitest.it-globalsetup.ts): in-process,
 * over stdio from the built bin, and over Streamable HTTP.
 */

import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { createServer, type Server } from 'node:http'
import type { AddressInfo } from 'node:net'
import { join } from 'node:path'
import { Client } from '@modelcontextprotocol/sdk/client/index.js'
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js'
import { StreamableHTTPClientTransport } from '@modelcontextprotocol/sdk/client/streamableHttp.js'
import { afterAll, beforeAll, describe, expect, it } from 'vitest'
import { singleGatewayHost } from './hosts/single-gateway.js'
import { createAgentServer } from './server.js'
import { connectInProcess, streamableHttpHandler } from './transports/index.js'

const PACKAGE = join(import.meta.dirname, '..')
const VERBS = [
  'start',
  'guide',
  'nodes',
  'landed',
  'alarms',
  'set',
  'invoke',
  'history',
]

let gatewayUrl = ''

beforeAll(() => {
  const port = readFileSync(
    join(PACKAGE, '.agent-it-server-port'),
    'utf8'
  ).trim()
  gatewayUrl = `http://localhost:${port}`
})

type Out = Record<string, unknown>
interface CallResult {
  isError?: boolean
  structuredContent?: Out
  content: { type: string; text: string }[]
}

async function call(
  client: Client,
  name: string,
  args: Out = {}
): Promise<Out> {
  const result = (await client.callTool({
    name,
    arguments: args,
  })) as CallResult
  if (result.isError) throw new Error(`${name}: ${result.content[0]?.text}`)
  return result.structuredContent as Out
}

interface NodeOut {
  id: string
  values: Record<
    string,
    Record<string, { value?: unknown; unit?: string; label?: string }>
  >
}

/** The demo fleet's nodes read through `nodes`, and the envsns air temperature of the first sensor. */
async function readDemoSite(
  client: Client
): Promise<{ nodes: NodeOut[]; sensor: NodeOut }> {
  const out = await call(client, 'nodes', { limit: 200 })
  const nodes = out['nodes'] as NodeOut[]
  const sensor = nodes.find(n => n.values['envsns']?.['air_temp'] !== undefined)
  if (!sensor) throw new Error('the demo fleet has no node reporting envsns')
  return { nodes, sensor }
}

describe('in-process against the demo mock', () => {
  let client: Client

  beforeAll(async () => {
    const { server } = await createAgentServer(
      singleGatewayHost({ baseUrl: gatewayUrl })
    )
    client = await connectInProcess(server, 'it')
  })
  afterAll(async () => client.close())

  it('lists the eight verbs', async () => {
    const { tools } = await client.listTools()
    expect(tools.map(t => t.name)).toEqual(VERBS)
  })

  it("starts with the gateway's version, its demo pack and the pack's guide", async () => {
    const out = await call(client, 'start')
    const gateway = (out['sites'] as { gateways: Out[] }[])[0]?.gateways[0]
    // The demo pack first; a repository that includes the framework may serve
    // the reference application with packs of its own after it.
    expect(gateway).toMatchObject({ id: 'gateway' })
    expect((gateway?.['packs'] as { id: string }[])[0]).toMatchObject({
      id: 'demo',
    })
    expect(gateway?.['coreVersion']).toMatch(/^\d+\.\d+\.\d+/)
    const topics = (out['guide'] as { topic: string }[]).map(t => t.topic)
    expect(topics).toEqual(
      expect.arrayContaining(['reading-a-site', 'demo/environment-sensor'])
    )
  })

  it('reads the demo nodes with their units', async () => {
    const { nodes, sensor } = await readDemoSite(client)
    expect(nodes.length).toBeGreaterThan(1)
    expect(sensor.values['envsns']?.['air_temp']).toMatchObject({ unit: '°C' })
    expect(typeof sensor.values['envsns']?.['air_temp']?.value).toBe('number')
  })

  it('reads a pack topic through the gateway', async () => {
    const out = await call(client, 'guide', {
      topic: 'demo/environment-sensor',
    })
    expect((out['topic'] as Out)['body']).toContain('envsns')
  })

  it('writes a threshold and sees it in flight, then landed once the node reports it', async () => {
    const { sensor } = await readDemoSite(client)
    const wrote = await call(client, 'set', {
      nodes: [sensor.id],
      values: { envsns: { temp_high: 61 } },
    })
    expect(wrote['notDone']).toEqual([])
    const watch = {
      nodes: [sensor.id],
      featureSet: 'envsns',
      property: 'temp_high',
    }
    const before = await call(client, 'landed', watch)
    expect(
      [...(before['notLanded'] as Out[]), ...(before['landed'] as Out[])][0]
    ).toMatchObject({ desired: 61 })
    // Mesh loops are off in this server: a poll is what carries the write and its echo.
    for (let i = 0; i < 3; i++)
      await fetch(`${gatewayUrl}/api/v1/dev/poll`, { method: 'POST' })
    const after = await call(client, 'landed', watch)
    expect(after['notLanded']).toEqual([])
    expect(after['landed']).toEqual([
      expect.objectContaining({ property: 'temp_high', reported: 61 }),
    ])
  })
})

describe('over stdio, from the built bin', () => {
  let client: Client

  beforeAll(async () => {
    execFileSync('npx', ['tsc', '-p', 'tsconfig.build.json'], {
      cwd: PACKAGE,
      stdio: 'inherit',
    })
    client = new Client({ name: 'it-stdio', version: '0.0.0' })
    await client.connect(
      new StdioClientTransport({
        command: process.execPath,
        args: [join(PACKAGE, 'dist', 'bin', 'stdio.js')],
        env: {
          ...(process.env as Record<string, string>),
          NODESCALE_GATEWAY_URL: gatewayUrl,
          NODESCALE_READ_ONLY: '1',
        },
      })
    )
  })
  afterAll(async () => client.close())

  it('lists the read verbs and reads the demo nodes with units', async () => {
    const { tools } = await client.listTools()
    expect(tools.map(t => t.name)).toEqual([
      'start',
      'guide',
      'nodes',
      'landed',
      'alarms',
      'history',
    ])
    const { sensor } = await readDemoSite(client)
    expect(sensor.values['envsns']?.['air_temp']).toMatchObject({ unit: '°C' })
  })
})

describe('over Streamable HTTP', () => {
  let http: Server
  let client: Client

  beforeAll(async () => {
    const handle = streamableHttpHandler(
      async () =>
        (await createAgentServer(singleGatewayHost({ baseUrl: gatewayUrl })))
          .server
    )
    http = createServer((req, res) => void handle(req, res))
    await new Promise<void>(resolve => http.listen(0, '127.0.0.1', resolve))
    const { port } = http.address() as AddressInfo
    client = new Client({ name: 'it-http', version: '0.0.0' })
    const transport = new StreamableHTTPClientTransport(
      new URL(`http://127.0.0.1:${port}/mcp`)
    )
    // The SDK types its optional transport fields loosely for exactOptionalPropertyTypes.
    await client.connect(transport as Parameters<Client['connect']>[0])
  })
  afterAll(async () => {
    await client.close()
    await new Promise(resolve => http.close(resolve))
  })

  it('lists the eight verbs and reads the demo nodes', async () => {
    const { tools } = await client.listTools()
    expect(tools.map(t => t.name)).toEqual(VERBS)
    const { nodes } = await readDemoSite(client)
    expect(nodes.length).toBeGreaterThan(1)
  })
})
