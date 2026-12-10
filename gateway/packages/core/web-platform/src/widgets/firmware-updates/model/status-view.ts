// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The Status tab's two tables, in progress and recent, from the rollouts and
 * the latest multicast update. Pure.
 *
 * Both ways an update is sent share one row: a multicast update on one mesh,
 * or a TFTP rollout node by node.
 */

import { formatTargetsLabel, type ServedTargets } from '../../../entities/firmware'
import type {
  MulticastUpdateView,
  RolloutSummary,
} from '../../../shared/api/generated/types.gen'
import { broadcastMeshLabel } from './broadcast-view'
import { toRolloutCard, type StatusView } from './rollout-view'
import { stepsLabel, toUpdateSummary } from './update-view'

/** Finished updates the Status tab lists. */
export const RECENT_LIMIT = 10

export interface StatusRow {
  readonly key: string
  /** The update's own screen. */
  readonly kind: 'broadcast' | 'rollout'
  readonly id: string
  /** "Main chip v1.1", "Main chip v1.1, App envsensor v0.3.2": the served labels. */
  readonly image: string
  /** "MCAST", "TFTP". */
  readonly transport: string
  /** The broadcast's mesh; null for a rollout, which reaches every mesh. */
  readonly mesh: string | null
  readonly status: StatusView
  readonly live: boolean
  /** 0-100: the share of the update's nodes finished, or of the rollout done. */
  readonly progress: number
  /** "2 updated · 1 not updated", "1 of 2 done · 1 failed". */
  readonly nodes: string
  /** A multicast update's own words for where it is; null for a rollout. */
  readonly detail: string | null
  readonly createdAt: RolloutSummary['createdAt']
}

function updateRow(u: MulticastUpdateView, served: ServedTargets): StatusRow {
  const s = toUpdateSummary(u, served)
  return {
    key: `broadcast:${u.updateId}`,
    kind: 'broadcast',
    id: u.updateId,
    image: stepsLabel(u, served),
    transport: 'MCAST',
    mesh: broadcastMeshLabel(u.meshId),
    status: s.status,
    live: s.live,
    progress: s.progress,
    nodes: `${u.updated} updated` + (u.notUpdated > 0 ? ` · ${u.notUpdated} not` : ''),
    detail: s.gatewaySummary,
    createdAt: u.createdAt,
  }
}

function rolloutRow(r: RolloutSummary, served: ServedTargets): StatusRow {
  const card = toRolloutCard(r, served)
  return {
    key: `rollout:${r.rolloutId}`,
    kind: 'rollout',
    id: r.rolloutId,
    image: formatTargetsLabel(r.firmwareTargets, ', ', served),
    transport: 'TFTP',
    mesh: null,
    status: card.status,
    live: card.live,
    progress: card.progress,
    nodes:
      `${r.devicesCompleted} of ${r.totalDevices} done` +
      (r.devicesFailed > 0 ? ` · ${r.devicesFailed} failed` : ''),
    detail: null,
    createdAt: r.createdAt,
  }
}

export interface StatusTables {
  readonly inProgress: readonly StatusRow[]
  /** Newest first, at most `RECENT_LIMIT`. */
  readonly recent: readonly StatusRow[]
}

export function toStatusTables(
  rollouts: readonly RolloutSummary[],
  update: MulticastUpdateView | null,
  served: ServedTargets
): StatusTables {
  const rows = [
    ...(update ? [updateRow(update, served)] : []),
    ...rollouts.map(r => rolloutRow(r, served)),
  ].sort((a, b) => b.createdAt.valueOf() - a.createdAt.valueOf())
  return {
    inProgress: rows.filter(r => r.live),
    recent: rows.filter(r => !r.live).slice(0, RECENT_LIMIT),
  }
}
