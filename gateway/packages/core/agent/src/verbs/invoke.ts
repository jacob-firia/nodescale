// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { z } from 'zod'
import { call } from '../gateway/client.js'
import { snapshot, type SnapshotNode } from '../gateway/facts.js'
import { fromPerson } from './ask.js'
import { OPERATIONS } from './operations.js'
import {
  defineVerb,
  failureText,
  fanOut,
  gatewayArg,
  pickGateway,
  ToolInputError,
  WRITE_FAN_OUT,
} from './shared.js'

const MAX_NODES = 50

export const invoke = defineVerb({
  name: 'invoke',
  title: 'Run an operation',
  description:
    'Run an operation from start on one or more nodes, e.g. identify or acknowledge-alarms. Acts on real devices: ' +
    'do it only when the person asked. Lists what was not done first.',
  writes: true,
  input: {
    gateway: gatewayArg,
    operation: z.enum(OPERATIONS.map(op => op.name) as [string, ...string[]]),
    nodes: z
      .array(z.string().min(1))
      .min(1)
      .max(MAX_NODES)
      .describe('Node ids'),
    args: z
      .record(z.string(), z.unknown())
      .optional()
      .describe('The operation\'s arguments, e.g. {"active": false}'),
  },
  output: {
    gateway: z.string(),
    operation: z.string(),
    notDone: z.array(z.object({ node: z.string(), reason: z.string() })),
    done: z.array(z.object({ node: z.string(), result: z.unknown() })),
  },
  async run(ctx, args, toolCall) {
    const op = OPERATIONS.find(o => o.name === args.operation)
    if (!op) throw new ToolInputError(`No operation ${args.operation}.`)
    const [only, ...others] = args.nodes
    if (op.oneNode && others.length > 0)
      throw new ToolInputError(
        `${op.name} runs on one node per call; you named ${args.nodes.length}.`
      )
    const given = op.fromPerson
      ? await fromPerson(
          toolCall,
          `${op.summary.split('.')[0]}: node ${only}.`,
          op.fromPerson,
          args.args ?? {},
          `call invoke ${op.name} again with the value in args.`
        )
      : (args.args ?? {})
    const parsed = op.args.safeParse(given)
    if (!parsed.success) {
      throw new ToolInputError(
        `Arguments for ${op.name}: ${parsed.error.issues.map(i => `${i.path.join('.') || 'args'}: ${i.message}`).join('; ')}`
      )
    }
    const { gateway } = await pickGateway(ctx, args.gateway)
    const caller = await ctx.host.identity.caller()
    const known = op.readsNode
      ? new Map<string, SnapshotNode>(
          (await snapshot(ctx.host.gateways, gateway.id)).nodes.map(n => [
            n.nodeId,
            n,
          ])
        )
      : undefined
    const results = await fanOut(args.nodes, WRITE_FAN_OUT, async node => {
      try {
        const seen = known?.get(node)
        if (known && !seen) throw new Error(`No node ${node} on this gateway.`)
        const step = op.request(node, parsed.data, seen, caller)
        if ('answer' in step) return { node, result: step.answer }
        const result = await call<unknown>(ctx.host.gateways, gateway.id, step)
        return { node, result }
      } catch (error) {
        return { node, reason: failureText(error) }
      }
    })
    return {
      gateway: gateway.id,
      operation: op.name,
      notDone: results.flatMap(r =>
        'reason' in r ? [{ node: r.node, reason: r.reason }] : []
      ),
      done: results.flatMap(r =>
        'result' in r ? [{ node: r.node, result: r.result }] : []
      ),
    }
  },
})
