// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { z } from 'zod'
import { readSite } from './nodes.js'
import { defineVerb, gatewayArg, nodeIdsArg } from './shared.js'

const RANK: Readonly<Record<string, number>> = {
  critical: 0,
  warning: 1,
  info: 2,
}

export const alarms = defineVerb({
  name: 'alarms',
  title: 'Read alarms',
  description:
    "The site's active alarms, most severe first, each with its node, severity and message as the gateway words them. " +
    'To acknowledge or clear them, use invoke.',
  writes: false,
  input: {
    gateway: gatewayArg,
    nodes: nodeIdsArg.optional().describe('Only these node ids'),
    severity: z.enum(['critical', 'warning', 'info']).optional(),
  },
  output: {
    header: z.object({
      gateway: z.string(),
      asOf: z.string(),
      nodes: z.number(),
      active: z.number(),
    }),
    alarms: z.array(
      z.object({
        node: z.string(),
        nodeName: z.string(),
        alarmId: z.number(),
        type: z.string(),
        severity: z.string(),
        message: z.string(),
        startedAt: z.string(),
        acknowledged: z.boolean(),
        returnedToNormal: z.boolean(),
      })
    ),
  },
  async run(ctx, args) {
    const { gateway, site, nodes } = await readSite(
      ctx,
      args.gateway,
      args.nodes
    )
    const list = nodes
      .flatMap(n =>
        n.alarms.map(a => ({ node: n.nodeId, nodeName: n.name, ...a }))
      )
      .filter(a => args.severity === undefined || a.severity === args.severity)
      .sort(
        (a, b) =>
          (RANK[a.severity] ?? 9) - (RANK[b.severity] ?? 9) ||
          a.node.localeCompare(b.node)
      )
    return {
      header: {
        gateway,
        asOf: site.asOf,
        nodes: nodes.length,
        active: list.length,
      },
      alarms: list,
    }
  },
})
