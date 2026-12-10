// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Where a written value stands, from the facts snapshot's sync state. Kept
 * apart from the landed verb so the mutation check can replace it where the
 * verb reads it.
 */

import type { SnapshotNode, SnapshotValue } from '../gateway/facts.js'

/** Where a written value stands, in the words a person needs. */
export type LandedState =
  | 'landed'
  | 'pending'
  | 'stuck'
  | 'offline'
  | 'failed'
  | 'nothing-written'

export function landedState(
  node: Pick<SnapshotNode, 'online'>,
  value: SnapshotValue
): LandedState {
  const status = value.syncStatus
  if (status === undefined && value.desired === undefined)
    return 'nothing-written'
  if (status === 'synced') return 'landed'
  if (status === 'error') return 'failed'
  if (value.stuck) return 'stuck'
  if (!node.online || status === 'offline') return 'offline'
  return 'pending'
}
