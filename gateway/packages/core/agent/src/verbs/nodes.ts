// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { z } from 'zod'
import {
  snapshot,
  type SiteSnapshot,
  type SnapshotNode,
} from '../gateway/facts.js'
import {
  defineVerb,
  gatewayArg,
  pickGateway,
  ToolInputError,
  type AgentContext,
} from './shared.js'

const DEFAULT_LIMIT = 50
const MAX_LIMIT = 200

/** The snapshot of the gateway a call means, and the nodes it names (all when it names none). */
export async function readSite(
  ctx: AgentContext,
  gatewayArgValue: string | undefined,
  ids: readonly string[] | undefined
): Promise<{ gateway: string; site: SiteSnapshot; nodes: SnapshotNode[] }> {
  const { gateway } = await pickGateway(ctx, gatewayArgValue)
  const site = await snapshot(ctx.host.gateways, gateway.id)
  if (ids === undefined)
    return { gateway: gateway.id, site, nodes: [...site.nodes] }
  const byId = new Map(site.nodes.map(n => [n.nodeId, n]))
  const unknown = ids.filter(id => !byId.has(id))
  if (unknown.length > 0) {
    throw new ToolInputError(
      `No node ${unknown.join(', ')} on gateway ${gateway.id}. Call nodes for the ids.`
    )
  }
  return {
    gateway: gateway.id,
    site,
    nodes: ids.map(id => byId.get(id) as SnapshotNode),
  }
}

export const headerOut = z.object({
  gateway: z.string(),
  asOf: z.string().describe('When the gateway read the site'),
  total: z.number().describe('Nodes on the gateway'),
  matched: z.number().describe('Nodes your filters kept'),
  returned: z.number(),
  excluded: z.number().describe('Nodes your filters left out'),
  offline: z
    .number()
    .describe(
      'Matched nodes that are offline: their values are their last report'
    ),
  truncated: z.boolean(),
})

const valueOut = z.object({
  value: z.unknown().optional(),
  label: z.string().optional(),
  unit: z.string().optional(),
  desired: z.unknown().optional(),
  syncStatus: z.string().optional(),
  stuck: z.boolean().optional(),
})

const nodeOut = z.object({
  id: z.string(),
  name: z.string(),
  online: z.boolean(),
  quality: z.string().describe('How fresh its values are'),
  values: z
    .record(z.string(), z.record(z.string(), valueOut))
    .describe(
      'By feature set then property: value, label, unit, and any write in flight'
    ),
  alarms: z.array(
    z.object({
      type: z.string(),
      severity: z.string(),
      message: z.string(),
      acknowledged: z.boolean(),
    })
  ),
  checklist: z.object({
    complete: z.boolean(),
    missing: z
      .array(
        z.object({
          item: z.string(),
          state: z.enum(['missing', 'pending']),
          featureSet: z.string().optional(),
          property: z.string().optional(),
          action: z.literal('put-in-service').optional(),
        })
      )
      .describe(
        'What it still needs to be in service: its name (rename), a setting to set (featureSet and property), or In service last, which an agent may do itself only where the item has action put-in-service (invoke put-in-service), otherwise a person does it; pending means written, not landed'
      ),
  }),
})

export const nodes = defineVerb({
  name: 'nodes',
  title: 'Read nodes',
  description:
    "Read the site's nodes: each value with its label and unit, writes still in flight, active alarms and what " +
    'a node still needs before it is in service. The header says how many nodes your filters left out.',
  writes: false,
  input: {
    gateway: gatewayArg,
    ids: z
      .array(z.string().min(1))
      .min(1)
      .max(MAX_LIMIT)
      .optional()
      .describe('Only these node ids'),
    featureSet: z
      .string()
      .optional()
      .describe('Only nodes with this feature set, and only its values'),
    online: z.boolean().optional(),
    alarmed: z
      .boolean()
      .optional()
      .describe('true: only nodes with an active alarm'),
    needsCommissioning: z
      .boolean()
      .optional()
      .describe('true: only nodes whose checklist is not complete'),
    limit: z
      .number()
      .int()
      .min(1)
      .max(MAX_LIMIT)
      .optional()
      .describe(`At most this many nodes (default ${DEFAULT_LIMIT})`),
  },
  output: { header: headerOut, nodes: z.array(nodeOut) },
  async run(ctx, args) {
    const {
      gateway,
      site,
      nodes: named,
    } = await readSite(ctx, args.gateway, args.ids)
    const matched = named.filter(
      n =>
        (args.featureSet === undefined || args.featureSet in n.values) &&
        (args.online === undefined || n.online === args.online) &&
        (args.alarmed === undefined || n.alarms.length > 0 === args.alarmed) &&
        (args.needsCommissioning === undefined ||
          !n.checklist.complete === args.needsCommissioning)
    )
    const limit = args.limit ?? DEFAULT_LIMIT
    const returned = matched.slice(0, limit)
    return {
      header: {
        gateway,
        asOf: site.asOf,
        total: site.nodes.length,
        matched: matched.length,
        returned: returned.length,
        excluded: site.nodes.length - matched.length,
        offline: matched.filter(n => !n.online).length,
        truncated: matched.length > returned.length,
      },
      nodes: returned.map(n => ({
        id: n.nodeId,
        name: n.name,
        online: n.online,
        quality: n.quality,
        values:
          args.featureSet === undefined
            ? n.values
            : { [args.featureSet]: n.values[args.featureSet] ?? {} },
        alarms: n.alarms.map(a => ({
          type: a.type,
          severity: a.severity,
          message: a.message,
          acknowledged: a.acknowledged,
        })),
        checklist: {
          complete: n.checklist.complete,
          missing: n.checklist.items.flatMap(i =>
            i.state === 'done'
              ? []
              : [
                  {
                    item: i.label,
                    state: i.state,
                    // The in-service flag is no setting: only its own route writes it.
                    ...(i.kind !== 'in_service' && i.featureSet
                      ? { featureSet: i.featureSet }
                      : {}),
                    ...(i.kind !== 'in_service' && i.propertyName
                      ? { property: i.propertyName }
                      : {}),
                    ...(i.action ? { action: i.action } : {}),
                  },
                ]
          ),
        },
      })),
    }
  },
})
