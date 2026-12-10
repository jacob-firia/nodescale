// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { z } from 'zod'
import { defineVerb, gatewayArg, pickGateway } from './shared.js'

/**
 * One node's history, from the host's history store. What "history" holds is
 * the host's: a gateway on its own answers from its 24-hour memory, a cloud
 * from the store it keeps. The verb picks the gateway the caller may see and
 * passes the store's answer through.
 */
export const history = defineVerb({
  name: 'history',
  title: "Read a node's history",
  description:
    'What one node reported over time, as far back as this host keeps it (a gateway on its own keeps ' +
    'its last 24 hours; a cloud may keep longer). For what the node reports now, use nodes.',
  writes: false,
  input: {
    gateway: gatewayArg,
    node: z.string().min(1).describe('Node id from nodes'),
  },
  output: {
    header: z.object({ gateway: z.string(), node: z.string() }),
    history: z.unknown(),
  },
  async run(ctx, args) {
    const { gateway } = await pickGateway(ctx, args.gateway)
    const answer = await ctx.host.history.history({
      gatewayId: gateway.id,
      nodeId: args.node,
    })
    return { header: { gateway: gateway.id, node: args.node }, history: answer }
  },
})
