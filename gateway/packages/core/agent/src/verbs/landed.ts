// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { z } from 'zod'
import { landedState } from './landed-state.js'
import { readSite } from './nodes.js'
import { defineVerb, gatewayArg, nodeIdsArg } from './shared.js'

const entryOut = z.object({
  node: z.string(),
  featureSet: z.string(),
  property: z.string(),
  state: z.enum([
    'landed',
    'pending',
    'stuck',
    'offline',
    'failed',
    'nothing-written',
  ]),
  desired: z.unknown().optional(),
  reported: z.unknown().optional(),
  syncStatus: z.string().optional(),
})

export const landed = defineVerb({
  name: 'landed',
  title: 'Check writes landed',
  description:
    'Whether written values reached the nodes: per node and property, landed, pending, stuck, offline or failed. ' +
    'Lists what has not landed first. Name a property to see it even with nothing written.',
  writes: false,
  input: {
    gateway: gatewayArg,
    nodes: nodeIdsArg.optional().describe('Only these node ids'),
    featureSet: z.string().optional(),
    property: z
      .string()
      .optional()
      .describe('Only this property (needs featureSet)'),
  },
  output: {
    header: z.object({
      gateway: z.string(),
      asOf: z.string(),
      nodes: z.number(),
      notLanded: z.number(),
    }),
    notLanded: z.array(entryOut),
    landed: z.array(entryOut),
  },
  async run(ctx, args) {
    const { gateway, site, nodes } = await readSite(
      ctx,
      args.gateway,
      args.nodes
    )
    const entries: z.infer<typeof entryOut>[] = []
    for (const node of nodes) {
      for (const [featureSet, props] of Object.entries(node.values)) {
        if (args.featureSet !== undefined && featureSet !== args.featureSet)
          continue
        for (const [property, value] of Object.entries(props)) {
          const named = args.property !== undefined
          if (named && property !== args.property) continue
          const state = landedState(node, value)
          if (state === 'nothing-written' && !named) continue
          entries.push({
            node: node.nodeId,
            featureSet,
            property,
            state,
            ...(value.desired !== undefined ? { desired: value.desired } : {}),
            ...(value.value !== undefined ? { reported: value.value } : {}),
            ...(value.syncStatus !== undefined
              ? { syncStatus: value.syncStatus }
              : {}),
          })
        }
      }
    }
    const notLanded = entries.filter(
      e => e.state !== 'landed' && e.state !== 'nothing-written'
    )
    return {
      header: {
        gateway,
        asOf: site.asOf,
        nodes: nodes.length,
        notLanded: notLanded.length,
      },
      notLanded,
      landed: entries.filter(
        e => e.state === 'landed' || e.state === 'nothing-written'
      ),
    }
  },
})
