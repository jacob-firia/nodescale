// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * What every verb shares: the context it runs in, how a gateway is chosen,
 * how a list of nodes is worked through a few at a time, and the shape a
 * verb is declared in so the server can register it with its annotations.
 */

import { z } from 'zod'
import { GatewayError } from '../gateway/client.js'
import type { AgentHost, GatewayRef, SiteRef } from '../host.js'
import type { Topic } from '../guide/topics.js'
import type { ToolCall } from './ask.js'

export interface ToolManifestEntry {
  readonly name: string
  readonly title: string
  /** True for a tool that changes something on a site; the client should ask the person first. */
  readonly writes: boolean
}

export interface AgentContext {
  readonly host: AgentHost
  /** The framework's own guide topics. */
  readonly topics: readonly Topic[]
  /** Every tool the server registered, filled in at registration. */
  readonly manifest: ToolManifestEntry[]
}

/** A mistake in the call the agent can correct; its message says how. */
export class ToolInputError extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'ToolInputError'
  }
}

export interface Verb<I extends z.ZodRawShape, O extends z.ZodRawShape> {
  readonly name: string
  readonly title: string
  readonly description: string
  /** A write verb is registered destructive, a read verb read-only; there is no third kind. */
  readonly writes: boolean
  readonly input: I
  readonly output: O
  run(
    ctx: AgentContext,
    args: z.objectOutputType<I, z.ZodTypeAny>,
    call: ToolCall
  ): Promise<z.objectOutputType<O, z.ZodTypeAny>>
}

export function defineVerb<I extends z.ZodRawShape, O extends z.ZodRawShape>(
  verb: Verb<I, O>
): Verb<I, O> {
  return verb
}

export const gatewayArg = z
  .string()
  .optional()
  .describe('Gateway id from start. Leave out when you can see one gateway.')

export const nodeIdsArg = z.array(z.string().min(1)).min(1).max(200)

/** The site and gateway a call means: the one named, or the only one the caller can see. */
export async function pickGateway(
  ctx: AgentContext,
  requested: string | undefined
): Promise<{ site: SiteRef; gateway: GatewayRef }> {
  const sites = await ctx.host.identity.sites()
  const all = sites.flatMap(site =>
    site.gateways.map(gateway => ({ site, gateway }))
  )
  if (requested !== undefined) {
    const found = all.find(({ gateway }) => gateway.id === requested)
    // One answer for "no such gateway" and "not yours", so a caller cannot probe.
    if (!found)
      throw new ToolInputError(
        `No gateway ${requested} that you can see. Call start for the list.`
      )
    return found
  }
  const [only, ...rest] = all
  if (!only) throw new ToolInputError('You can see no gateway.')
  if (rest.length > 0) {
    const ids = all
      .map(({ site, gateway }) => `${gateway.id} (${site.name})`)
      .join(', ')
    throw new ToolInputError(
      `You can see ${all.length} gateways; name one with gateway: ${ids}.`
    )
  }
  return only
}

/** Runs `work` over `items` at most `width` at a time, keeping the input order in the results. */
export async function fanOut<T, R>(
  items: readonly T[],
  width: number,
  work: (item: T) => Promise<R>
): Promise<R[]> {
  const results: R[] = new Array<R>(items.length)
  let next = 0
  async function worker(): Promise<void> {
    while (next < items.length) {
      const index = next++
      results[index] = await work(items[index] as T)
    }
  }
  await Promise.all(
    Array.from({ length: Math.min(width, items.length) }, worker)
  )
  return results
}

/** What to tell the agent about a failure: the gateway's own words, or the error's. */
export function failureText(error: unknown): string {
  if (error instanceof GatewayError) return `${error.status}: ${error.detail}`
  if (error instanceof Error) return error.message
  return String(error)
}

export const WRITE_FAN_OUT = 5
