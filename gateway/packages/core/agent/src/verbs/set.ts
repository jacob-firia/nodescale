// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { z } from 'zod'
import { call } from '../gateway/client.js'
import { nodePath } from '../gateway/facts.js'
import {
  defineVerb,
  failureText,
  fanOut,
  gatewayArg,
  pickGateway,
  WRITE_FAN_OUT,
} from './shared.js'

const MAX_NODES = 50
// The gateway's source taxonomy: an agent's tool wrote this.
const SOURCE = { kind: 'operator', subsystem: 'operator.agent' } as const

interface UpdateReply {
  readonly status: string
  readonly message: string
  readonly appliedProperties?: Record<string, Record<string, unknown>> | null
  readonly failedProperties?: Record<string, string[]> | null
}

export const set = defineVerb({
  name: 'set',
  title: 'Write settings',
  description:
    'Write property values to one or more nodes (the same values to each). Changes real devices: do it only when ' +
    'the person asked. Lists what was not done first; then call landed to confirm the nodes took the values.',
  writes: true,
  input: {
    gateway: gatewayArg,
    nodes: z
      .array(z.string().min(1))
      .min(1)
      .max(MAX_NODES)
      .describe('Node ids to write to'),
    values: z
      .record(z.string(), z.record(z.string(), z.unknown()))
      .describe(
        'By feature set then property, e.g. {"<set>": {"<property>": <value>}}'
      ),
  },
  output: {
    gateway: z.string(),
    notDone: z.array(
      z.object({
        node: z.string(),
        reason: z.string(),
        failed: z.record(z.string(), z.array(z.string())).optional(),
      })
    ),
    accepted: z.array(
      z.object({ node: z.string(), status: z.string(), message: z.string() })
    ),
    next: z.string(),
  },
  async run(ctx, args) {
    const { gateway } = await pickGateway(ctx, args.gateway)
    const body = {
      properties: args.values,
      sourceKind: SOURCE.kind,
      sourceSubsystem: SOURCE.subsystem,
    }
    const results = await fanOut(args.nodes, WRITE_FAN_OUT, async node => {
      const request = {
        method: 'PUT' as const,
        path: `${nodePath(node)}/properties`,
        body,
      }
      try {
        const reply = await call<UpdateReply>(
          ctx.host.gateways,
          gateway.id,
          request
        )
        const failed = reply.failedProperties ?? undefined
        const refused = failed !== undefined && Object.keys(failed).length > 0
        return refused
          ? { done: false as const, node, reason: reply.message, failed }
          : {
              done: true as const,
              node,
              status: reply.status,
              message: reply.message,
            }
      } catch (error) {
        return { done: false as const, node, reason: failureText(error) }
      }
    })
    const notDone = results.flatMap(r =>
      r.done
        ? []
        : [
            {
              node: r.node,
              reason: r.reason,
              ...(r.failed ? { failed: r.failed } : {}),
            },
          ]
    )
    const accepted = results.flatMap(r =>
      r.done ? [{ node: r.node, status: r.status, message: r.message }] : []
    )
    return {
      gateway: gateway.id,
      notDone,
      accepted,
      next:
        accepted.length > 0
          ? 'Accepted is not landed. Call landed for these nodes until each value shows landed.'
          : 'Nothing was written.',
    }
  },
})
