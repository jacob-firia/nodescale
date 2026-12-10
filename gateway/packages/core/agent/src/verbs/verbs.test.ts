// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Client } from '@modelcontextprotocol/sdk/client/index.js'
import { InMemoryTransport } from '@modelcontextprotocol/sdk/inMemory.js'
import { ElicitRequestSchema } from '@modelcontextprotocol/sdk/types.js'
import { describe, expect, it } from 'vitest'
import { createAgentServer } from '../server.js'
import { connectInProcess } from '../transports/index.js'
import { fakeHost, ok, SNAPSHOT, type FakeHost } from '../testing/fake-host.js'
import type { ChecklistItem, SiteSnapshot } from '../gateway/facts.js'
import { landedState } from './landed-state.js'

// The tests read deep into each tool's structured output, whose shape its own output schema already checks.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Out = Record<string, any>

async function connect(host: FakeHost, readOnly = false) {
  const { server } = await createAgentServer(host, { readOnly })
  return connectInProcess(server, 'unit')
}

async function callTool(
  host: FakeHost,
  name: string,
  args: Record<string, unknown> = {}
) {
  const client = await connect(host)
  const result = await client.callTool({ name, arguments: args })
  await client.close()
  return result as {
    isError?: boolean
    structuredContent?: Record<string, unknown>
    content: { text: string }[]
  }
}

describe('start', () => {
  it('names the caller, the gateways with versions and packs, the topics, operations and tools', async () => {
    const out = (await callTool(fakeHost(), 'start')).structuredContent as Out
    expect(out['caller']).toMatchObject({ subject: 'pat', role: 'operator' })
    expect(out['sites'][0].gateways[0]).toMatchObject({
      id: 'gw-1',
      version: '1.2.3',
      coreVersion: '0.4.0',
      packs: [{ id: 'demo' }],
    })
    const topics = out['guide'].map((t: { topic: string }) => t.topic)
    expect(topics).toContain('reading-a-site')
    expect(topics).toContain('demo/environment-sensor')
    const ops = out['operations'].map((o: { name: string }) => o.name)
    expect(ops).toEqual([
      'identify',
      'acknowledge-alarms',
      'clear-returned-alarms',
      'rename',
      'put-in-service',
      'demo/change-an-alarm-threshold',
    ])
    expect(out['tools'].map((t: { name: string }) => t.name)).toEqual([
      'start',
      'guide',
      'nodes',
      'landed',
      'alarms',
      'set',
      'invoke',
      'history',
    ])
  })

  it('reports a gateway it cannot reach instead of failing', async () => {
    const host = fakeHost()
    host.routes.set('GET /api/v1/system/version', () => ({
      status: 503,
      body: { detail: 'starting' },
    }))
    const out = (await callTool(host, 'start')).structuredContent as Out
    expect(out['sites'][0].gateways[0].error).toContain('503: starting')
  })
})

describe('guide', () => {
  it('lists the topics with no arguments, without reading their bodies', async () => {
    const host = fakeHost()
    const out = (await callTool(host, 'guide')).structuredContent as Out
    expect(out['index'].length).toBe(10)
    expect(out['index']).toContainEqual({
      topic: 'demo/change-an-alarm-threshold',
      summary: 'Set a threshold and confirm it.',
      kind: 'operation',
    })
    expect(
      host.requests.filter(r => r.request.path.includes('/topics/'))
    ).toEqual([])
  })

  it('reads a framework topic, and one section of a pack topic', async () => {
    const whole = (await callTool(fakeHost(), 'guide', { topic: 'alarms' }))
      .structuredContent as Out
    expect(whole['topic'].body).toContain('#')
    const part = (
      await callTool(fakeHost(), 'guide', {
        topic: 'demo/environment-sensor',
        section: 'settings',
      })
    ).structuredContent as Out
    expect(part['topic'].body).toBe(
      '## Settings\n\ntemp_high is the high alarm threshold.'
    )
    expect(part['topic'].sections).toEqual(['Settings', 'Alarms'])
  })

  it('names the sections when the one asked for is not there', async () => {
    const result = await callTool(fakeHost(), 'guide', {
      topic: 'demo/environment-sensor',
      section: 'wiring',
    })
    expect(result.isError).toBe(true)
    expect(result.content[0]?.text).toContain('Settings, Alarms')
  })

  it('searches across framework and pack topics', async () => {
    const out = (await callTool(fakeHost(), 'guide', { search: 'threshold' }))
      .structuredContent as Out
    expect(out['matches'].map((m: { topic: string }) => m.topic)).toContain(
      'demo/environment-sensor'
    )
  })
})

describe('nodes', () => {
  it('filters and says how many nodes it left out', async () => {
    const out = (
      await callTool(fakeHost(), 'nodes', { alarmed: true, online: true })
    ).structuredContent as Out
    expect(out['header']).toMatchObject({
      gateway: 'gw-1',
      total: 3,
      matched: 1,
      excluded: 2,
      offline: 0,
      truncated: false,
    })
    expect(out['nodes'][0]).toMatchObject({
      id: 'tst_node-1',
      checklist: {
        complete: false,
        missing: [
          {
            item: 'Sample interval',
            state: 'pending',
            featureSet: 'envsns',
            property: 'sample_interval',
          },
        ],
      },
    })
    expect(out['nodes'][0].values.envsns.air_temp).toEqual({
      value: 21.5,
      label: 'Air temperature',
      unit: '°C',
    })
  })

  it('narrows values to one feature set and truncates at the limit', async () => {
    const out = (
      await callTool(fakeHost(), 'nodes', { featureSet: 'envsns', limit: 1 })
    ).structuredContent as Out
    expect(out['header']).toMatchObject({
      matched: 2,
      returned: 1,
      truncated: true,
    })
    expect(Object.keys(out['nodes'][0].values)).toEqual(['envsns'])
  })

  it('refuses an unknown node id by name', async () => {
    const result = await callTool(fakeHost(), 'nodes', { ids: ['nope'] })
    expect(result.isError).toBe(true)
    expect(result.content[0]?.text).toContain('No node nope')
  })

  it('asks which gateway when the caller can see two', async () => {
    const host = fakeHost([
      { id: 's1', name: 'A', gateways: [{ id: 'g1', name: 'one' }] },
      { id: 's2', name: 'B', gateways: [{ id: 'g2', name: 'two' }] },
    ])
    const result = await callTool(host, 'nodes')
    expect(result.content[0]?.text).toContain('You can see 2 gateways')
    const named = await callTool(host, 'nodes', { gateway: 'g2' })
    expect(named.isError).toBeFalsy()
    expect(host.requests.at(-1)?.gatewayId).toBe('g2')
    const hidden = await callTool(host, 'nodes', { gateway: 'g9' })
    expect(hidden.content[0]?.text).toContain('No gateway g9 that you can see')
  })
})

describe('landed', () => {
  it('lists what has not landed first', async () => {
    const out = (await callTool(fakeHost(), 'landed')).structuredContent as Out
    expect(
      out['notLanded'].map((e: { node: string; state: string }) => [
        e.node,
        e.state,
      ])
    ).toEqual([
      ['tst_node-1', 'pending'],
      ['tst_node-2', 'stuck'],
    ])
    expect(out['landed'].map((e: { property: string }) => e.property)).toEqual([
      'sample_interval',
    ])
  })

  it('shows a named property even with nothing written', async () => {
    const out = (
      await callTool(fakeHost(), 'landed', {
        nodes: ['tst_node-1'],
        featureSet: 'envsns',
        property: 'air_temp',
      })
    ).structuredContent as Out
    expect(out['landed']).toEqual([
      {
        node: 'tst_node-1',
        featureSet: 'envsns',
        property: 'air_temp',
        state: 'nothing-written',
        reported: 21.5,
      },
    ])
  })

  it('maps each sync state', () => {
    expect(landedState({ online: true }, { syncStatus: 'synced' })).toBe(
      'landed'
    )
    expect(landedState({ online: true }, { syncStatus: 'error' })).toBe(
      'failed'
    )
    expect(
      landedState({ online: false }, { desired: 1, syncStatus: 'pending' })
    ).toBe('offline')
    expect(landedState({ online: true }, { syncStatus: 'offline' })).toBe(
      'offline'
    )
    expect(
      landedState({ online: true }, { desired: 1, syncStatus: 'sent' })
    ).toBe('pending')
    expect(landedState({ online: true }, { desired: 1, stuck: true })).toBe(
      'stuck'
    )
    expect(landedState({ online: true }, { value: 3 })).toBe('nothing-written')
  })
})

describe('alarms', () => {
  it('puts the most severe first and filters by severity', async () => {
    const out = (await callTool(fakeHost(), 'alarms')).structuredContent as Out
    expect(out['alarms'].map((a: { severity: string }) => a.severity)).toEqual([
      'critical',
      'warning',
    ])
    const warn = (await callTool(fakeHost(), 'alarms', { severity: 'warning' }))
      .structuredContent as Out
    expect(warn['header']).toMatchObject({ active: 1 })
  })
})

describe('set', () => {
  it('writes to each node and reports refusals first', async () => {
    const host = fakeHost()
    host.routes.set('PUT *', request =>
      request.path.includes('tst_node-2')
        ? {
            status: 409,
            body: {
              title: 'Conflict',
              detail: 'node is offline and the property is volatile',
            },
          }
        : request.path.includes('tst_node-3')
          ? ok({
              status: 'partial',
              message: '1 refused',
              failedProperties: { envsns: ['temp_high: above 85'] },
            })
          : ok({ status: 'queued', message: 'queued 1 property' })
    )
    const out = (
      await callTool(host, 'set', {
        nodes: ['tst_node-1', 'tst_node-2', 'tst_node-3'],
        values: { envsns: { temp_high: 35 } },
      })
    ).structuredContent as Out
    expect(out['notDone']).toEqual([
      {
        node: 'tst_node-2',
        reason: '409: node is offline and the property is volatile',
      },
      {
        node: 'tst_node-3',
        reason: '1 refused',
        failed: { envsns: ['temp_high: above 85'] },
      },
    ])
    expect(out['accepted']).toEqual([
      { node: 'tst_node-1', status: 'queued', message: 'queued 1 property' },
    ])
    const puts = host.requests.filter(r => r.request.method === 'PUT')
    expect(puts[0]?.request).toEqual({
      method: 'PUT',
      path: '/api/v1/nodes/tst_node-1/properties',
      body: {
        properties: { envsns: { temp_high: 35 } },
        sourceKind: 'operator',
        sourceSubsystem: 'operator.agent',
      },
    })
  })

  it('writes at most five nodes at a time', async () => {
    const host = fakeHost()
    let inFlight = 0
    let most = 0
    host.routes.set('PUT *', async () => {
      most = Math.max(most, ++inFlight)
      await new Promise(r => setTimeout(r, 5))
      inFlight--
      return ok({ status: 'queued', message: 'ok' })
    })
    const nodes = Array.from({ length: 12 }, (_, i) => `n${i}`)
    const out = (
      await callTool(host, 'set', {
        nodes,
        values: { envsns: { temp_high: 30 } },
      })
    ).structuredContent as Out
    expect(out['accepted']).toHaveLength(12)
    expect(most).toBe(5)
  })
})

describe('history', () => {
  it("answers from the host's history store, for the gateway the caller can see", async () => {
    const out = (await callTool(fakeHost(), 'history', { node: 'tst_node-1' }))
      .structuredContent as Out
    expect(out).toEqual({
      header: { gateway: 'gw-1', node: 'tst_node-1' },
      history: { node: 'tst_node-1', points: [] },
    })
  })

  it('refuses a gateway the caller cannot see, as every verb does', async () => {
    const result = await callTool(fakeHost(), 'history', {
      gateway: 'gw-elsewhere',
      node: 'tst_node-1',
    })
    expect(result.isError).toBe(true)
    expect(result.content[0]?.text).toContain('No gateway gw-elsewhere')
  })

  it('stays registered when the server is read-only', async () => {
    const client = await connect(fakeHost(), true)
    const { tools } = await client.listTools()
    await client.close()
    expect(tools.map(t => t.name)).toContain('history')
  })
})

describe('invoke', () => {
  it('acknowledges alarms in the name of the caller the host knows', async () => {
    const host = fakeHost()
    host.routes.set('POST *', () => ok({ acknowledgedCount: 1 }))
    await callTool(host, 'invoke', {
      operation: 'acknowledge-alarms',
      nodes: ['tst_node-1'],
    })
    expect(host.requests.at(-1)?.request).toEqual({
      method: 'POST',
      path: '/api/v1/nodes/tst_node-1/acknowledge-all',
      body: { userId: 'pat' },
    })
  })

  it('runs an operation with its own arguments', async () => {
    const host = fakeHost()
    host.routes.set('POST *', () => ok({ status: 'ok', active: false }))
    const out = (
      await callTool(host, 'invoke', {
        operation: 'identify',
        nodes: ['tst_node-1'],
        args: { active: false },
      })
    ).structuredContent as Out
    expect(out['done']).toEqual([
      { node: 'tst_node-1', result: { status: 'ok', active: false } },
    ])
    expect(host.requests.at(-1)?.request).toEqual({
      method: 'POST',
      path: '/api/v1/nodes/tst_node-1/identify',
      body: { active: false },
    })
  })

  it("refuses arguments outside the operation's schema", async () => {
    const result = await callTool(fakeHost(), 'invoke', {
      operation: 'acknowledge-alarms',
      nodes: ['tst_node-1'],
      args: { all: true },
    })
    expect(result.isError).toBe(true)
    expect(result.content[0]?.text).toContain(
      'Arguments for acknowledge-alarms'
    )
  })
})

/** A client whose person answers each elicitation with `reply`, keeping the requests. */
async function clientWithPerson(
  host: FakeHost,
  reply: {
    action: 'accept' | 'decline' | 'cancel'
    content?: Record<string, string>
  }
) {
  const { server } = await createAgentServer(host)
  const [clientSide, serverSide] = InMemoryTransport.createLinkedPair()
  await server.connect(serverSide)
  const client = new Client(
    { name: 'unit-person', version: '0.0.0' },
    { capabilities: { elicitation: {} } }
  )
  const asked: { message: string; requestedSchema: unknown }[] = []
  client.setRequestHandler(ElicitRequestSchema, request => {
    asked.push(request.params as (typeof asked)[number])
    return reply
  })
  await client.connect(clientSide)
  return { client, asked }
}

describe('rename', () => {
  const renamed = (host: FakeHost) =>
    host.routes.set('PUT *', request =>
      ok({
        status: 'success',
        newName: (request.body as { name: string }).name,
      })
    )

  it('takes a name the agent was given', async () => {
    const host = fakeHost()
    renamed(host)
    const out = (
      await callTool(host, 'invoke', {
        operation: 'rename',
        nodes: ['tst_node-1'],
        args: { name: 'Cold room east' },
      })
    ).structuredContent as Out
    expect(out['notDone']).toEqual([])
    expect(host.requests.at(-1)?.request).toEqual({
      method: 'PUT',
      path: '/api/v1/nodes/tst_node-1/name',
      body: { name: 'Cold room east' },
    })
  })

  it('tells the agent to ask the person when its client cannot be asked, and writes nothing', async () => {
    const host = fakeHost()
    renamed(host)
    const result = await callTool(host, 'invoke', {
      operation: 'rename',
      nodes: ['tst_node-1'],
    })
    expect(result.isError).toBe(true)
    expect(result.content[0]?.text).toMatch(
      /^Nothing was done\. Ask the person for name .*never choose it yourself\. Then call invoke rename again/
    )
    expect(host.requests.some(r => r.request.method === 'PUT')).toBe(false)
  })

  it('asks the person through elicitation and writes the name they give', async () => {
    const host = fakeHost()
    renamed(host)
    const { client, asked } = await clientWithPerson(host, {
      action: 'accept',
      content: { name: '  Loading dock  ' },
    })
    const result = await client.callTool({
      name: 'invoke',
      arguments: { operation: 'rename', nodes: ['tst_node-1'] },
    })
    await client.close()
    expect(result.isError).toBeFalsy()
    expect(asked).toHaveLength(1)
    expect(asked[0]?.message).toContain('tst_node-1')
    expect(asked[0]?.requestedSchema).toMatchObject({
      required: ['name'],
      properties: { name: { type: 'string', maxLength: 100 } },
    })
    expect(host.requests.at(-1)?.request.body).toEqual({ name: 'Loading dock' })
  })

  it('writes nothing when the person declines', async () => {
    const host = fakeHost()
    renamed(host)
    const { client } = await clientWithPerson(host, { action: 'decline' })
    const result = (await client.callTool({
      name: 'invoke',
      arguments: { operation: 'rename', nodes: ['tst_node-1'] },
    })) as { isError?: boolean; content: { text: string }[] }
    await client.close()
    expect(result.isError).toBe(true)
    expect(result.content[0]?.text).toBe(
      'The person declined. Nothing was done.'
    )
    expect(host.requests.some(r => r.request.method === 'PUT')).toBe(false)
  })

  it('names one node per call', async () => {
    const result = await callTool(fakeHost(), 'invoke', {
      operation: 'rename',
      nodes: ['tst_node-1', 'tst_node-2'],
      args: { name: 'Twin' },
    })
    expect(result.isError).toBe(true)
    expect(result.content[0]?.text).toBe(
      'rename runs on one node per call; you named 2.'
    )
  })
})

describe('put-in-service', () => {
  const NAME: ChecklistItem = { kind: 'name', label: 'Name', state: 'done' }
  const FLAG = (action?: 'put-in-service'): ChecklistItem => ({
    kind: 'in_service',
    label: 'In service',
    state: 'missing',
    ...(action ? { action } : {}),
  })

  /** A host whose one node has `items` and `complete`, answering every PATCH. */
  function hostWith(items: readonly ChecklistItem[], complete: boolean) {
    const host = fakeHost()
    const first = SNAPSHOT.nodes[0]!
    const site: SiteSnapshot = {
      ...SNAPSHOT,
      nodes: [{ ...first, checklist: { complete, items } }],
    }
    host.routes.set('GET /api/v1/facts/snapshot', () => ok(site))
    host.routes.set('PATCH *', () => ok({ status: 'success' }))
    return host
  }

  const run = (host: FakeHost) =>
    callTool(host, 'invoke', {
      operation: 'put-in-service',
      nodes: ['tst_node-1'],
    }).then(r => r.structuredContent as Out)

  const patches = (host: FakeHost) =>
    host.requests.filter(r => r.request.method === 'PATCH')

  it('sets the flag when the gateway gives the item its action and nothing else is left', async () => {
    const host = hostWith([NAME, FLAG('put-in-service')], false)
    const out = await run(host)
    expect(out['notDone']).toEqual([])
    expect(patches(host).map(r => r.request)).toEqual([
      {
        method: 'PATCH',
        path: '/api/v1/nodes/tst_node-1/commissioned',
        body: {
          isCommissioned: true,
          reason: 'checklist complete; put in service by agent',
        },
      },
    ])
  })

  it('leaves a flag with no action to a person, and sends nothing', async () => {
    const host = hostWith([NAME, FLAG()], false)
    const out = await run(host)
    expect(out['notDone']).toEqual([
      {
        node: 'tst_node-1',
        reason:
          "Putting tst_node-1 in service is a person's decision at the device: ask an operator to do it in the console.",
      },
    ])
    expect(patches(host)).toEqual([])
  })

  it('refuses while other items are missing, naming them', async () => {
    const host = hostWith(
      [
        { kind: 'name', label: 'Name', state: 'missing' },
        FLAG('put-in-service'),
      ],
      false
    )
    const out = await run(host)
    expect((out['notDone'] as { reason: string }[])[0]?.reason).toBe(
      'tst_node-1 is not ready: it still needs Name (missing). Finish those first.'
    )
    expect(patches(host)).toEqual([])
  })

  it('answers that a node with no flag and a complete checklist is in service, and sends nothing', async () => {
    const host = hostWith([NAME], true)
    const out = await run(host)
    expect(out['done']).toEqual([
      { node: 'tst_node-1', result: { inService: true, changed: false } },
    ])
    expect(patches(host)).toEqual([])
  })

  it('shows an in-service item with its action and never as a setting to set', async () => {
    const flag: ChecklistItem = {
      ...FLAG('put-in-service'),
      featureSet: 'node',
      propertyName: 'commissioned',
    }
    const read = (
      await callTool(hostWith([NAME, flag], false), 'nodes', {
        needsCommissioning: true,
      })
    ).structuredContent as Out
    expect(read['nodes'][0].checklist.missing).toEqual([
      { item: 'In service', state: 'missing', action: 'put-in-service' },
    ])
    const personal = (
      await callTool(
        hostWith([NAME, { ...flag, action: null }], false),
        'nodes',
        {
          needsCommissioning: true,
        }
      )
    ).structuredContent as Out
    expect(personal['nodes'][0].checklist.missing).toEqual([
      { item: 'In service', state: 'missing' },
    ])
  })

  it("takes in service from the gateway's complete, never recomputing it from the items", async () => {
    // The two disagree on purpose: every item done, but the gateway says not complete.
    const host = hostWith([NAME], false)
    const read = (await callTool(host, 'nodes', { needsCommissioning: true }))
      .structuredContent as Out
    expect(read['nodes'].map((n: { id: string }) => n.id)).toEqual([
      'tst_node-1',
    ])
    expect(read['nodes'][0].checklist.complete).toBe(false)
    const out = await run(hostWith([NAME], false))
    expect(out['done']).toEqual([])
    expect((out['notDone'] as { reason: string }[])[0]?.reason).toBe(
      "tst_node-1's checklist is not complete, and it has no in-service flag to set."
    )
  })
})
