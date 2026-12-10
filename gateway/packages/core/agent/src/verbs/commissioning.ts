// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Commissioning: bringing a node into service. A node is in service when its
 * checklist is complete (the gateway's own list: a name a person chose, and
 * each setting its spec marks `commission` written and synced), so most of
 * the work is the ordinary verbs: `nodes` with `needsCommissioning` lists the
 * nodes and what each still needs, `invoke identify` lets the person find
 * one, `set` writes a setting and `landed` confirms it. What this module adds
 * is the step only a person can decide (the node's name) and, for a kind with
 * an in-service flag, setting that flag where the gateway allows an agent to.
 *
 * Whether a node is in service is never worked out here: it is the
 * checklist's `complete`, and for a kind with a flag the checklist has an
 * `in_service` item. Whether an agent may set the flag is the item's
 * `action`, which the gateway gives only to a kind that declares its flag
 * moves no hardware. This module names no kind.
 */

import { z } from 'zod'
import { nodePath, type SnapshotNode } from '../gateway/facts.js'
import { OperationRefused, type Operation } from './operations.js'

const PUT_IN_SERVICE = 'put-in-service'
const REASON = 'checklist complete; put in service by agent'

function stillNeeded(node: SnapshotNode): string {
  return node.checklist.items
    .filter(i => i.state !== 'done' && i.kind !== 'in_service')
    .map(i => `${i.label} (${i.state})`)
    .join(', ')
}

/** What putting `node` in service takes: a call, an answer that it already is, or a refusal. */
function putInService(id: string, node: SnapshotNode | undefined) {
  if (!node) throw new OperationRefused(`No node ${id}.`)
  const flag = node.checklist.items.find(i => i.kind === 'in_service')
  if (node.checklist.complete)
    return { answer: { inService: true, changed: false } }
  const needed = stillNeeded(node)
  if (needed)
    throw new OperationRefused(
      `${id} is not ready: it still needs ${needed}. Finish those first.`
    )
  if (!flag)
    throw new OperationRefused(
      `${id}'s checklist is not complete, and it has no in-service flag to set.`
    )
  if (flag.action !== PUT_IN_SERVICE)
    throw new OperationRefused(
      `Putting ${id} in service is a person's decision at the device: ask an operator to do it in the console.`
    )
  return {
    method: 'PATCH' as const,
    path: `${nodePath(id)}/commissioned`,
    body: { isCommissioned: true, reason: REASON },
  }
}

const NAME_MAX = 100

export const COMMISSIONING_OPERATIONS: readonly Operation[] = [
  {
    name: 'rename',
    summary:
      'Give one node the name the person chose. Never choose a name yourself: leave name out and the person is asked.',
    args: z.object({ name: z.string().trim().min(1).max(NAME_MAX) }).strict(),
    fromPerson: {
      name: {
        title: 'Name',
        description: 'the name the person wants the node to have',
        maxLength: NAME_MAX,
      },
    },
    oneNode: true,
    request: (id, args: { name: string }) => ({
      method: 'PUT',
      path: `${nodePath(id)}/name`,
      body: { name: args.name },
    }),
  },
  {
    name: PUT_IN_SERVICE,
    summary:
      'Put a node in service once everything else on its checklist is done, where its kind lets an agent do that; otherwise says why not.',
    args: z.object({}).strict(),
    readsNode: true,
    request: (id, _args, node) => putInService(id, node),
  },
]
