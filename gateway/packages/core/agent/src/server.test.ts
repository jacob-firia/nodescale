// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import { z } from 'zod'
import {
  descriptionBytes,
  MAX_DESCRIPTION_BYTES,
  MAX_TOOLS,
  overBudget,
} from './budget.js'
import {
  createAgentServer,
  READ_ONLY,
  VERBS,
  type HostTool,
  type RawHostTool,
  type VerbName,
} from './server.js'
import { connectInProcess } from './transports/index.js'
import { fakeHost } from './testing/fake-host.js'
import type { SnapshotNode } from './gateway/facts.js'
import { OPERATIONS } from './verbs/operations.js'

const VERB_NAMES: readonly VerbName[] = [
  'start',
  'guide',
  'nodes',
  'landed',
  'alarms',
  'set',
  'invoke',
  'history',
]
const WRITE_VERBS = new Set(['set', 'invoke'])

/**
 * Six read-only host tools shaped like the ones a cloud host adds to the core:
 * the description and argument-description lengths of a real deployment's
 * history and navigation tools, under neutral names.
 */
const CLOUD_SHAPED: readonly {
  name: string
  description: number
  args: readonly number[]
}[] = [
  { name: 'host_tool_1', description: 80, args: [] },
  { name: 'host_tool_2', description: 88, args: [43] },
  { name: 'host_tool_3', description: 504, args: [48, 59, 25, 66, 39, 31, 42] },
  { name: 'host_tool_4', description: 474, args: [48, 59, 66, 39] },
  { name: 'host_tool_5', description: 421, args: [59, 25, 27, 66, 39, 31, 42] },
  { name: 'host_tool_6', description: 424, args: [59, 25, 66, 39, 32, 42] },
]

function standIn(shape: (typeof CLOUD_SHAPED)[number]): HostTool {
  return {
    name: shape.name,
    title: shape.name,
    description: 'd'.repeat(shape.description),
    writes: false,
    input: Object.fromEntries(
      shape.args.map((n, i) => [
        `a${i}`,
        z.string().optional().describe('a'.repeat(n)),
      ])
    ),
    output: { rows: z.array(z.unknown()) },
    run: async () => ({ rows: [] }),
  }
}

async function listTools(
  options: Parameters<typeof createAgentServer>[1] = {}
) {
  const { server } = await createAgentServer(fakeHost(), options)
  const client = await connectInProcess(server)
  const { tools } = await client.listTools()
  const instructions = client.getInstructions()
  await client.close()
  return { tools, instructions }
}

describe('the agent server', () => {
  it('lists the eight verbs', async () => {
    const { tools } = await listTools()
    expect(tools.map(t => t.name)).toEqual(VERB_NAMES)
  })

  it('gives every tool an output schema, a title and one annotation kind: write verbs destructive, read verbs read-only', async () => {
    const { tools } = await listTools()
    for (const tool of tools) {
      expect(tool.outputSchema, tool.name).toBeDefined()
      expect(tool.title, tool.name).toBeTruthy()
      if (WRITE_VERBS.has(tool.name)) {
        expect(tool.annotations, tool.name).toMatchObject({
          readOnlyHint: false,
          destructiveHint: true,
        })
      } else {
        expect(tool.annotations, tool.name).toMatchObject({
          readOnlyHint: true,
          destructiveHint: false,
        })
      }
    }
  })

  it('registers only the read verbs when read-only', async () => {
    const { tools, instructions } = await listTools({ readOnly: true })
    expect(tools.map(t => t.name)).toEqual(
      VERB_NAMES.filter(n => !WRITE_VERBS.has(n))
    )
    expect(instructions).toContain('read-only')
  })

  it("assembles its instructions from the framework's topics and the installed packs' guides", async () => {
    const { instructions } = await listTools()
    expect(instructions).toContain('- reading-a-site:')
    expect(instructions).toContain('- demo/environment-sensor:')
    expect(instructions).toMatch(/name and its id together[\s\S]*full key/)
  })

  it("takes a host's own tools after the verbs, with the same annotations", async () => {
    const { tools } = await listTools({ hostTools: CLOUD_SHAPED.map(standIn) })
    expect(tools.map(t => t.name)).toEqual([
      ...VERB_NAMES,
      ...CLOUD_SHAPED.map(s => s.name),
    ])
    expect(tools.at(-1)?.annotations).toMatchObject({ readOnlyHint: true })
  })

  it('refuses a host tool that takes a verb name', async () => {
    const clash = { ...standIn(CLOUD_SHAPED[0]!), name: 'nodes' }
    await expect(
      createAgentServer(fakeHost(), { hostTools: [clash] })
    ).rejects.toThrow('tool nodes is registered twice')
  })

  it("fits the verbs and four host tools of a cloud's size within the budget", async () => {
    const { tools } = await listTools({
      hostTools: CLOUD_SHAPED.slice(0, 4).map(standIn),
    })
    expect(tools.length).toBe(MAX_TOOLS)
    expect(overBudget(tools)).toEqual([])
  })

  it('reports a fifth host tool as over budget', async () => {
    const { tools } = await listTools({
      hostTools: CLOUD_SHAPED.slice(0, 5).map(standIn),
    })
    expect(overBudget(tools)).toEqual([
      `${MAX_TOOLS + 1} tools, over ${MAX_TOOLS}`,
    ])
  })

  it('counts every description a client shows the model', async () => {
    const { tools } = await listTools({
      hostTools: [standIn(CLOUD_SHAPED[2]!)],
    })
    const verbsOnly = descriptionBytes(tools.slice(0, -1))
    expect(descriptionBytes(tools) - verbsOnly).toBe(
      504 + 48 + 59 + 25 + 66 + 39 + 31 + 42
    )
    expect(MAX_DESCRIPTION_BYTES).toBe(8192)
  })

  it('names every verb in VerbName, in VERBS order', () => {
    expect(VERBS.map(v => v.name)).toEqual(VERB_NAMES)
  })
})

/** A host tool that answers in its own words, as a host with clients that already hold its tool list does. */
function rawTool(
  name: string,
  run: RawHostTool['run'] = async () => ({
    content: [{ type: 'text', text: `${name} answered` }],
  })
): RawHostTool {
  return {
    raw: true,
    name,
    description: `The ${name} tool.`,
    writes: false,
    input: { site: z.string().describe('A site') },
    annotations: false,
    run,
  }
}

async function call(
  options: Parameters<typeof createAgentServer>[1],
  name: string
) {
  const { server } = await createAgentServer(fakeHost(), options)
  const client = await connectInProcess(server)
  const answer = await client.callTool({ name, arguments: { site: 's' } })
  await client.close()
  return answer
}

describe("a host's opt-outs", () => {
  it('registers the named verbs in VERBS order, whatever order they are named in', async () => {
    const { tools } = await listTools({ verbs: ['nodes', 'start'] })
    expect(tools.map(t => t.name)).toEqual(['start', 'nodes'])
  })

  it('registers no verb when verbs is false, and only the host tools', async () => {
    const { tools } = await listTools({
      verbs: false,
      hostTools: [rawTool('one'), rawTool('two')],
    })
    expect(tools.map(t => t.name)).toEqual(['one', 'two'])
  })

  it("takes a host's own instructions, or none", async () => {
    expect(
      (await listTools({ instructions: 'Only history.' })).instructions
    ).toBe('Only history.')
    expect((await listTools({ instructions: false })).instructions).toBe(
      undefined
    )
  })

  it('lists a tool with no title, output or annotations with only its name, description and input', async () => {
    const { tools } = await listTools({
      verbs: false,
      hostTools: [rawTool('one')],
    })
    // What reaches the wire: the client's parse sets absent fields to undefined.
    const wire = JSON.parse(JSON.stringify(tools[0])) as object
    expect(Object.keys(wire).sort()).toEqual(
      ['description', 'execution', 'inputSchema', 'name'].sort()
    )
  })

  it('lists the same input schema for a tool whatever it opts out of', async () => {
    const { tools } = await listTools({
      verbs: false,
      hostTools: [
        rawTool('raw'),
        {
          ...standIn(CLOUD_SHAPED[0]!),
          name: 'structured',
          input: rawTool('x').input,
        },
      ],
    })
    expect(tools[0]!.inputSchema).toEqual(tools[1]!.inputSchema)
  })

  it("returns a raw tool's answer as it is", async () => {
    const answer = await call(
      { verbs: false, hostTools: [rawTool('one')] },
      'one'
    )
    expect(answer).toEqual({
      content: [{ type: 'text', text: 'one answered' }],
    })
  })

  it('turns an error a raw tool throws into a failure answer', async () => {
    const answer = await call(
      {
        verbs: false,
        hostTools: [
          rawTool('one', async () => {
            throw new Error('the store is down')
          }),
        ],
      },
      'one'
    )
    expect(answer).toEqual({
      isError: true,
      content: [{ type: 'text', text: 'The call failed: the store is down' }],
    })
  })

  it('still gives a structured tool with no output schema its structured answer', async () => {
    const tool: HostTool = {
      name: 'plain',
      description: 'A plain tool.',
      writes: false,
      input: {},
      run: async () => ({ rows: 1 }),
    }
    const { tools } = await listTools({ verbs: false, hostTools: [tool] })
    expect(tools[0]!.outputSchema).toBeUndefined()
    expect(tools[0]!.title).toBeUndefined()
    expect(tools[0]!.annotations).toEqual(READ_ONLY)
    const { server } = await createAgentServer(fakeHost(), {
      verbs: false,
      hostTools: [tool],
    })
    const client = await connectInProcess(server)
    const answer = await client.callTool({ name: 'plain', arguments: {} })
    await client.close()
    expect(answer.structuredContent).toEqual({ rows: 1 })
  })
})

const READY_FOR_SERVICE: SnapshotNode = {
  nodeId: 'n-1',
  name: 'Node',
  deviceId: 'AA:00',
  online: true,
  quality: 'fresh',
  values: {},
  alarms: [],
  checklist: {
    complete: false,
    items: [
      { kind: 'name', label: 'Name', state: 'done' },
      {
        kind: 'in_service',
        label: 'In service',
        state: 'missing',
        action: 'put-in-service',
      },
    ],
  },
}

describe('the drift guard: a tool that changes a site is destructive', () => {
  // Arguments that make each read verb do its whole read, so every request it
  // can make is seen.
  const READ_CALLS: Record<string, Record<string, unknown>> = {
    start: {},
    guide: { topic: 'alarms' },
    nodes: {},
    landed: {},
    alarms: {},
    history: { node: 'n-1' },
  }

  it('a read-only tool sends only GET requests', async () => {
    const { tools } = await listTools()
    const readOnly = tools.filter(t => t.annotations?.readOnlyHint)
    expect(readOnly.map(t => t.name).sort()).toEqual(
      Object.keys(READ_CALLS).sort()
    )
    for (const tool of readOnly) {
      const host = fakeHost()
      const { server } = await createAgentServer(host)
      const client = await connectInProcess(server)
      await client.callTool({
        name: tool.name,
        arguments: READ_CALLS[tool.name],
      })
      await client.close()
      const methods = new Set(host.requests.map(r => r.request.method))
      expect([...methods], tool.name).toEqual(['GET'])
    }
  })

  it('every operation invoke runs maps to a non-GET route, and invoke is destructive', async () => {
    for (const op of OPERATIONS) {
      const args = op.args.parse(
        Object.fromEntries(Object.keys(op.fromPerson ?? {}).map(k => [k, 'x']))
      )
      // A node whose state makes the operation act rather than answer.
      const step = op.request('n-1', args, READY_FOR_SERVICE, {
        subject: 'pat',
        kind: 'human',
      })
      expect('method' in step && step.method, op.name).toMatch(
        /^(POST|PUT|PATCH|DELETE)$/
      )
    }
    const { tools } = await listTools()
    const invoke = tools.find(t => t.name === 'invoke')
    expect(invoke?.annotations).toMatchObject({
      readOnlyHint: false,
      destructiveHint: true,
    })
  })
})
