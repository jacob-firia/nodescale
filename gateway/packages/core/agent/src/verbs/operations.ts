// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The operations `invoke` runs: framework actions on one node at a time, each
 * with its own argument schema and the gateway route that performs it. A
 * pack's operations are guide topics of kind `operation`, recipes an agent
 * follows with `set` and `landed`; none is executable here yet.
 */

import { z } from 'zod'
import { nodePath, type SnapshotNode } from '../gateway/facts.js'
import type { Caller, HttpMethod } from '../host.js'
import type { AskField } from './ask.js'
import { COMMISSIONING_OPERATIONS } from './commissioning.js'

export interface Operation<A extends z.ZodTypeAny = z.ZodTypeAny> {
  readonly name: string
  readonly summary: string
  readonly args: A
  /** Arguments only the person can give; asked for when the agent leaves them out. */
  readonly fromPerson?: Readonly<Record<string, AskField>>
  /** Runs on exactly one node per call (a name, say, belongs to one node). */
  readonly oneNode?: boolean
  /** Needs the node as the facts snapshot has it, to decide what to do. */
  readonly readsNode?: boolean
  /**
   * The gateway call for one node, or an answer with no call to make. Throws
   * `OperationRefused` when the node's state rules the operation out.
   * `caller` is who the host says is calling, for a route that records it.
   */
  request(
    nodeId: string,
    args: z.infer<A>,
    node: SnapshotNode | undefined,
    caller: Caller
  ): Step
}

export type Step =
  | { method: HttpMethod; path: string; body?: unknown }
  | { answer: unknown }

/** The node's own state rules the operation out; the message says why and what to do. */
export class OperationRefused extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'OperationRefused'
  }
}

export function operation<A extends z.ZodTypeAny>(
  op: Operation<A>
): Operation<A> {
  return op
}

export const OPERATIONS: readonly Operation[] = [
  operation({
    name: 'identify',
    summary:
      "Blink a node's light so a person can find it; active: false stops it.",
    args: z.object({ active: z.boolean().default(true) }).strict(),
    request: (id, args) => ({
      method: 'POST',
      path: `${nodePath(id)}/identify`,
      body: { active: args.active },
    }),
  }),
  operation({
    name: 'acknowledge-alarms',
    summary:
      'Acknowledge every alarm on a node that has returned to normal (returnedToNormal in alarms): a person has seen it, and it is archived. An alarm whose cause has not cleared cannot be acknowledged and stays active.',
    args: z.object({}).strict(),
    // The gateway records who acknowledged each alarm.
    request: (id, _args, _node, caller) => ({
      method: 'POST',
      path: `${nodePath(id)}/acknowledge-all`,
      body: { userId: caller.subject },
    }),
  }),
  operation({
    name: 'clear-returned-alarms',
    summary:
      "Remove from a node's active list the alarms that have returned to normal and were acknowledged some other way.",
    args: z.object({}).strict(),
    request: id => ({ method: 'POST', path: `${nodePath(id)}/clear-rtn` }),
  }),
  ...COMMISSIONING_OPERATIONS,
]
