// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { z } from 'zod'
import {
  packGuides,
  packTopic,
  parseTopicKey,
  topicKey,
  type PackGuide,
} from '../gateway/facts.js'
import { section, sections, type Topic } from '../guide/topics.js'
import {
  defineVerb,
  gatewayArg,
  pickGateway,
  ToolInputError,
  type AgentContext,
} from './shared.js'

const MAX_MATCHES = 8
const MAX_LINES = 3

interface Located extends Topic {
  readonly topic: string
}

/**
 * The installed packs and their topics on the gateway the call means; none
 * when the caller named no gateway and there is no one gateway to pick.
 */
async function installedPacks(
  ctx: AgentContext,
  gateway: string | undefined
): Promise<{ gatewayId: string; packs: PackGuide[] } | undefined> {
  let gatewayId: string
  try {
    gatewayId = (await pickGateway(ctx, gateway)).gateway.id
  } catch (error) {
    if (gateway === undefined) return undefined
    throw error
  }
  return { gatewayId, packs: await packGuides(ctx.host.gateways, gatewayId) }
}

/** Every topic the caller can read, bodies and all: the framework's, then each installed pack's as `pack/topic`. */
async function allTopics(
  ctx: AgentContext,
  gateway: string | undefined
): Promise<Located[]> {
  const framework = ctx.topics.map(t => ({ ...t, topic: t.name }))
  const installed = await installedPacks(ctx, gateway)
  if (!installed) return framework
  const fetched = await Promise.all(
    installed.packs.flatMap(pack =>
      pack.topics.map(t =>
        packTopic(ctx.host.gateways, installed.gatewayId, pack.id, t.name)
      )
    )
  )
  return [
    ...framework,
    ...fetched.map(t => ({ ...t, topic: topicKey(t.packId, t.name) })),
  ]
}

const topicOut = z.object({
  topic: z.string(),
  summary: z.string(),
  kind: z.string().nullable(),
  sections: z.array(z.string()),
  body: z.string(),
})

export const guide = defineVerb({
  name: 'guide',
  title: 'Read the guide',
  description:
    'Read one guide topic (or one section of it), or search the topics. With neither, lists the topics. ' +
    'A pack topic is named pack/topic.',
  writes: false,
  input: {
    topic: z
      .string()
      .optional()
      .describe(
        'A topic name from start, e.g. reading-a-site or <pack>/<topic>'
      ),
    section: z
      .string()
      .optional()
      .describe('One "## " heading of the topic, to read only that part'),
    search: z
      .string()
      .min(2)
      .optional()
      .describe('Words to find in the topics'),
    gateway: gatewayArg,
  },
  output: {
    topic: topicOut.optional(),
    matches: z
      .array(
        z.object({
          topic: z.string(),
          summary: z.string(),
          lines: z.array(z.string()),
        })
      )
      .optional(),
    index: z
      .array(
        z.object({
          topic: z.string(),
          summary: z.string(),
          kind: z.string().nullable(),
        })
      )
      .optional(),
  },
  async run(ctx, args) {
    if (args.topic !== undefined) {
      const wanted = args.topic.trim()
      const local = ctx.topics.find(t => t.name === wanted)
      let found: Located | undefined = local
        ? { ...local, topic: local.name }
        : undefined
      const key = found ? undefined : parseTopicKey(wanted)
      if (key) {
        const { gateway } = await pickGateway(ctx, args.gateway)
        try {
          const t = await packTopic(
            ctx.host.gateways,
            gateway.id,
            key.packId,
            key.name
          )
          found = { ...t, topic: wanted }
        } catch {
          found = undefined
        }
      }
      if (!found)
        throw new ToolInputError(
          `No topic ${wanted}. Call guide with no arguments for the list.`
        )
      let body = found.body
      if (args.section !== undefined) {
        const part = section(found.body, args.section)
        if (part === null) {
          throw new ToolInputError(
            `Topic ${found.topic} has no section "${args.section}"; its sections: ${sections(found.body).join(', ')}.`
          )
        }
        body = part
      }
      return {
        topic: {
          topic: found.topic,
          summary: found.summary,
          kind: found.kind,
          sections: sections(found.body),
          body,
        },
      }
    }
    if (args.search !== undefined) {
      const topics = await allTopics(ctx, args.gateway)
      const words = args.search.toLowerCase().split(/\s+/).filter(Boolean)
      const hits = (text: string): boolean =>
        words.every(w => text.toLowerCase().includes(w))
      const matches = topics
        .map(t => {
          const lines = t.body
            .split('\n')
            .filter(
              line =>
                line.trim() && words.some(w => line.toLowerCase().includes(w))
            )
          return {
            t,
            lines,
            score: (hits(`${t.topic} ${t.summary}`) ? 100 : 0) + lines.length,
          }
        })
        .filter(
          ({ t, lines }) =>
            hits(`${t.topic} ${t.summary} ${t.body}`) &&
            (lines.length > 0 || hits(t.summary))
        )
        .sort((a, b) => b.score - a.score)
        .slice(0, MAX_MATCHES)
        .map(({ t, lines }) => ({
          topic: t.topic,
          summary: t.summary,
          lines: lines.slice(0, MAX_LINES).map(l => l.trim()),
        }))
      return { matches }
    }
    // The index needs each topic's name, summary and kind, which the pack list already gives.
    const installed = await installedPacks(ctx, args.gateway)
    return {
      index: [
        ...ctx.topics.map(t => ({
          topic: t.name,
          summary: t.summary,
          kind: t.kind,
        })),
        ...(installed?.packs ?? []).flatMap(pack =>
          pack.topics.map(t => ({
            topic: topicKey(pack.id, t.name),
            summary: t.summary,
            kind: t.kind,
          }))
        ),
      ],
    }
  },
})
