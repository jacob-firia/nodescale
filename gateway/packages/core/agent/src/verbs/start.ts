// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { z } from 'zod'
import {
  packGuides,
  topicKey,
  version,
  type PackGuide,
} from '../gateway/facts.js'
import { failureText, defineVerb } from './shared.js'
import { OPERATIONS } from './operations.js'

const CHARTER =
  'You read and change a site of mesh-connected devices for the person you work with. ' +
  'Read with nodes, landed and alarms; every value comes from the gateway with its unit, so never derive one. ' +
  'Change things only with set or invoke, only when the person asked, and confirm each change with landed. ' +
  'Read a guide topic before an operation you have not done before.'

const gatewayOut = z.object({
  id: z.string(),
  name: z.string(),
  online: z.boolean().optional(),
  version: z.string().optional(),
  coreVersion: z.string().optional(),
  packs: z.array(z.object({ id: z.string(), version: z.string() })).optional(),
  error: z.string().optional(),
})

export const start = defineVerb({
  name: 'start',
  title: 'Start here',
  description:
    'Call first. Who you are, the sites and gateways you can see with their versions and packs, the charter, ' +
    'the guide topics, the operations you can run, and the tools.',
  writes: false,
  input: {},
  output: {
    caller: z.object({
      subject: z.string(),
      kind: z.string(),
      displayName: z.string().optional(),
      role: z.string().optional(),
    }),
    charter: z.string(),
    sites: z.array(
      z.object({
        id: z.string(),
        name: z.string(),
        product: z.string().optional(),
        gateways: z.array(gatewayOut),
      })
    ),
    guide: z.array(
      z.object({
        topic: z.string(),
        summary: z.string(),
        kind: z.string().nullable(),
      })
    ),
    operations: z.array(
      z.object({ name: z.string(), summary: z.string(), how: z.string() })
    ),
    tools: z.array(
      z.object({ name: z.string(), title: z.string(), writes: z.boolean() })
    ),
  },
  async run(ctx) {
    const caller = await ctx.host.identity.caller()
    const visible = await ctx.host.identity.sites()
    const packTopics = new Map<
      string,
      PackGuide['topics'][number] & { pack: string }
    >()
    const sites = await Promise.all(
      visible.map(async site => ({
        id: site.id,
        name: site.name,
        ...(site.product !== undefined ? { product: site.product } : {}),
        gateways: await Promise.all(
          site.gateways.map(async gateway => {
            const base = {
              id: gateway.id,
              name: gateway.name,
              ...(gateway.online !== undefined
                ? { online: gateway.online }
                : {}),
            }
            try {
              const [v, guides] = await Promise.all([
                version(ctx.host.gateways, gateway.id),
                packGuides(ctx.host.gateways, gateway.id),
              ])
              for (const pack of guides) {
                for (const topic of pack.topics)
                  packTopics.set(topicKey(pack.id, topic.name), {
                    ...topic,
                    pack: pack.id,
                  })
              }
              return {
                ...base,
                version: v.version,
                ...(v.coreVersion !== undefined
                  ? { coreVersion: v.coreVersion }
                  : {}),
                packs: (v.packs ?? []).map(p => ({
                  id: p.id,
                  version: p.version,
                })),
              }
            } catch (error) {
              return {
                ...base,
                error: `not reachable now (${failureText(error)})`,
              }
            }
          })
        ),
      }))
    )
    const guide = [
      ...ctx.topics.map(t => ({
        topic: t.name,
        summary: t.summary,
        kind: t.kind,
      })),
      ...[...packTopics].map(([topic, t]) => ({
        topic,
        summary: t.summary,
        kind: t.kind,
      })),
    ]
    const operations = [
      ...OPERATIONS.map(op => ({
        name: op.name,
        summary: op.summary,
        how: `invoke with operation: "${op.name}"`,
      })),
      ...[...packTopics]
        .filter(([, t]) => t.kind === 'operation')
        .map(([topic, t]) => ({
          name: topic,
          summary: t.summary,
          how: `guide topic "${topic}", then the steps it gives`,
        })),
    ]
    return {
      caller: {
        subject: caller.subject,
        kind: caller.kind,
        ...(caller.displayName !== undefined
          ? { displayName: caller.displayName }
          : {}),
        ...(caller.role !== undefined ? { role: caller.role } : {}),
      },
      charter: CHARTER,
      sites,
      guide,
      operations,
      tools: ctx.manifest.map(t => ({ ...t })),
    }
  },
})
