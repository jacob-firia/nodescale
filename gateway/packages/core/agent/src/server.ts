// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The agent server: one MCP server with the site verbs, built the same way for
 * every host and transport. A host passes what it is (`AgentHost`), may make
 * the server read-only, and may add tools of its own.
 */

import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js'
import type { RequestHandlerExtra } from '@modelcontextprotocol/sdk/shared/protocol.js'
import {
  ElicitResultSchema,
  type CallToolResult,
  type ServerNotification,
  type ServerRequest,
  type ToolAnnotations,
} from '@modelcontextprotocol/sdk/types.js'
import type { z } from 'zod'
import { packGuides, topicKey, type PackGuide } from './gateway/facts.js'
import { frameworkTopics, type Topic } from './guide/topics.js'
import type { AgentHost } from './host.js'
import { alarms } from './verbs/alarms.js'
import type { AskField, Person, ToolCall } from './verbs/ask.js'
import { guide } from './verbs/guide.js'
import { history } from './verbs/history.js'
import { invoke } from './verbs/invoke.js'
import { landed } from './verbs/landed.js'
import { nodes } from './verbs/nodes.js'
import { set } from './verbs/set.js'
import {
  ToolInputError,
  failureText,
  type AgentContext,
  type Verb,
} from './verbs/shared.js'
import { start } from './verbs/start.js'

export const VERBS = [
  start,
  guide,
  nodes,
  landed,
  alarms,
  set,
  invoke,
  history,
] as const

export type VerbName =
  | 'start'
  | 'guide'
  | 'nodes'
  | 'landed'
  | 'alarms'
  | 'set'
  | 'invoke'
  | 'history'

export const READ_ONLY: ToolAnnotations = {
  readOnlyHint: true,
  destructiveHint: false,
  openWorldHint: true,
}
export const DESTRUCTIVE: ToolAnnotations = {
  readOnlyHint: false,
  destructiveHint: true,
  idempotentHint: false,
  openWorldHint: true,
}

interface HostToolShape {
  readonly name: string
  /** Listed as the tool's title and its annotations' title; a tool without one lists neither. */
  readonly title?: string
  readonly description: string
  readonly writes: boolean
  readonly input: z.ZodRawShape
  /** False lists no annotations, for a host whose clients already hold its tool list. */
  readonly annotations?: false
}

/** A tool whose answer is an object: listed with its output schema and returned as structured content. */
export interface StructuredHostTool extends HostToolShape {
  readonly raw?: false
  /** The answer's schema; a tool without one lists no output schema. */
  readonly output?: z.ZodRawShape
  /** `call.person` is there when the client can ask the person (see `verbs/ask.ts`). */
  run(
    args: Record<string, unknown>,
    call: ToolCall
  ): Promise<Record<string, unknown>>
}

/** A tool that writes its own MCP answer, returned as it is. An error it throws is still a failure answer. */
export interface RawHostTool extends HostToolShape {
  readonly raw: true
  run(args: Record<string, unknown>, call: ToolCall): Promise<CallToolResult>
}

export type HostTool = StructuredHostTool | RawHostTool

export interface AgentServerOptions {
  /** Register only the read verbs (and only read-only host tools). */
  readonly readOnly?: boolean
  /**
   * The verbs to register, always in `VERBS` order: every one by default,
   * those named, or none (false) for a host that serves only its own tools.
   */
  readonly verbs?: false | readonly VerbName[]
  /**
   * The server's instructions: by default built from the topics and the packs
   * of the gateways the caller can see; a host's own text; or none (false).
   */
  readonly instructions?: string | false
  /** A host's own tools, registered after the verbs with the same rules. */
  readonly hostTools?: readonly HostTool[]
  readonly name?: string
  readonly version?: string
  /** The framework topics; defaults to this package's `guide/`. */
  readonly topics?: readonly Topic[]
}

/** The server's instructions: how to begin, the rules for writes, and every topic it can read. */
export function buildInstructions(
  topics: readonly Topic[],
  packs: readonly PackGuide[],
  readOnly: boolean
): string {
  const lines = [
    'Tools for a site of mesh-connected devices behind a NodeScale gateway.',
    'Begin with start. Read values with nodes; never compute a value, unit or alarm severity the tools already give.',
    'When you report on a node, give its name and its id together.',
    'Name a setting by its full key: the feature set and the property joined by a dot.',
    readOnly
      ? 'This server is read-only.'
      : 'set and invoke change real devices: use them only when the person asked, and confirm each write with landed. ' +
        "A node's name, and any value only the person knows, comes from the person: never make one up.",
    'Read a guide topic with guide before an operation you have not done. Topics:',
    ...topics.map(t => `- ${t.name}: ${t.summary}`),
  ]
  const seen = new Set<string>()
  for (const pack of packs) {
    for (const t of pack.topics) {
      const key = topicKey(pack.id, t.name)
      if (seen.has(key)) continue
      seen.add(key)
      lines.push(`- ${key}: ${t.summary}`)
    }
  }
  return lines.join('\n')
}

/** Every installed pack's guide on the gateways the caller can see; a gateway that does not answer adds none. */
async function visiblePacks(host: AgentHost): Promise<PackGuide[]> {
  try {
    const sites = await host.identity.sites()
    const ids = sites.flatMap(s => s.gateways.map(g => g.id))
    const lists = await Promise.all(
      ids.map(id => packGuides(host.gateways, id).catch(() => []))
    )
    return lists.flat()
  } catch {
    return []
  }
}

type Extra = RequestHandlerExtra<ServerRequest, ServerNotification>

/**
 * The person behind this call's client, when the client declared elicitation
 * in form mode (an empty capability is form mode, from before URL mode was
 * added). A stateless transport builds a server per request that never sees
 * the client's initialize, so it has no person and tools fall back.
 */
function personFor(server: McpServer, extra: Extra): Person | undefined {
  const declared = server.server.getClientCapabilities()?.elicitation
  if (declared === undefined) return undefined
  if (Object.keys(declared).length > 0 && declared.form === undefined)
    return undefined
  return {
    async ask(message: string, fields: Readonly<Record<string, AskField>>) {
      const properties = Object.fromEntries(
        Object.entries(fields).map(([key, f]) => [
          key,
          {
            type: 'string' as const,
            title: f.title,
            description: f.description,
            minLength: 1,
            ...(f.maxLength === undefined ? {} : { maxLength: f.maxLength }),
          },
        ])
      )
      const reply = await extra.sendRequest(
        {
          method: 'elicitation/create',
          params: {
            message,
            requestedSchema: {
              type: 'object',
              properties,
              required: Object.keys(fields),
            },
          },
        },
        ElicitResultSchema
      )
      if (reply.action !== 'accept' || !reply.content)
        return { kind: 'declined' }
      const values: Record<string, string> = {}
      for (const key of Object.keys(fields)) {
        const value = reply.content[key]
        if (typeof value === 'string') values[key] = value
      }
      return { kind: 'answered', values }
    },
  }
}

function result(structured: Record<string, unknown>) {
  return {
    structuredContent: structured,
    content: [{ type: 'text' as const, text: JSON.stringify(structured) }],
  }
}

function failure(error: unknown) {
  const text =
    error instanceof ToolInputError
      ? error.message
      : `The call failed: ${failureText(error)}`
  return { isError: true, content: [{ type: 'text' as const, text }] }
}

export async function createAgentServer(
  host: AgentHost,
  options: AgentServerOptions = {}
): Promise<{ server: McpServer; context: AgentContext }> {
  const readOnly = options.readOnly ?? false
  const topics = options.topics ?? frameworkTopics()
  const context: AgentContext = { host, topics, manifest: [] }
  const instructions =
    options.instructions === false
      ? undefined
      : (options.instructions ??
        buildInstructions(topics, await visiblePacks(host), readOnly))
  const server = new McpServer(
    {
      name: options.name ?? 'nodescale-agent',
      version: options.version ?? '0.0.0',
    },
    instructions === undefined ? {} : { instructions }
  )

  const register = (
    tool: Omit<StructuredHostTool, 'run'> | Omit<RawHostTool, 'run'>,
    run: (
      args: Record<string, unknown>,
      call: ToolCall
    ) => Promise<Record<string, unknown>>
  ): void => {
    if (readOnly && tool.writes) return
    if (context.manifest.some(t => t.name === tool.name))
      throw new Error(`tool ${tool.name} is registered twice`)
    const output = tool.raw ? undefined : tool.output
    server.registerTool(
      tool.name,
      {
        ...(tool.title === undefined ? {} : { title: tool.title }),
        description: tool.description,
        inputSchema: tool.input,
        ...(output === undefined ? {} : { outputSchema: output }),
        ...(tool.annotations === false
          ? {}
          : {
              annotations: {
                ...(tool.title === undefined ? {} : { title: tool.title }),
                ...(tool.writes ? DESTRUCTIVE : READ_ONLY),
              },
            }),
      },
      (async (args: Record<string, unknown>, extra: Extra) => {
        try {
          const person = personFor(server, extra)
          const answer = await run(args, person ? { person } : {})
          return tool.raw ? answer : result(answer)
        } catch (error) {
          return failure(error)
        }
      }) as never
    )
    context.manifest.push({
      name: tool.name,
      title: tool.title ?? tool.name,
      writes: tool.writes,
    })
  }

  const wanted: readonly string[] =
    options.verbs === false ? [] : (options.verbs ?? VERBS.map(v => v.name))
  for (const verb of VERBS as readonly Verb<z.ZodRawShape, z.ZodRawShape>[]) {
    if (!wanted.includes(verb.name)) continue
    register(
      verb,
      (args, call) =>
        verb.run(context, args as never, call) as Promise<
          Record<string, unknown>
        >
    )
  }
  for (const tool of options.hostTools ?? [])
    register(tool, (args, call) => tool.run(args, call))
  return { server, context }
}
