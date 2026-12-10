// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Firmware-rollout view model for the console dashboard's OTA status card.
 *
 * Source: `GET /firmware/rollouts` (RolloutListResponse) — a generic core
 * surface. The card is credible-not-complete: it summarises up to a few
 * rollouts (in-flight first, then most recent), showing per-rollout progress,
 * device tallies, and target versions. Pure transform, unit-testable without
 * React.
 */

import type { RolloutSummary } from '../../../shared/api/generated/types.gen'
import type { Tone } from '../../ui/tones'

/** The RolloutSummary fields this card reads (createdAt is not used). */
type RolloutInput = Pick<
  RolloutSummary,
  | 'rolloutId'
  | 'status'
  | 'hadFailures'
  | 'devicesFailed'
  | 'devicesCompleted'
  | 'totalDevices'
  | 'currentStage'
  | 'totalStages'
  | 'overallProgress'
  | 'firmwareTargets'
>

/** Rollout status strings that mean the rollout has settled (no more work). */
const TERMINAL_STATUSES = new Set([
  'completed',
  'complete',
  'done',
  'succeeded',
  'cancelled',
  'canceled',
  'failed',
  'error',
  'rolled_back',
  'rolledback',
])

/** True while a rollout is still doing work (anything not terminal). */
export function isActiveRolloutStatus(status: string): boolean {
  return !TERMINAL_STATUSES.has(status.trim().toLowerCase())
}

/** Title-case a snake/kebab status token: `in_progress` → `In Progress`. */
function humanizeStatus(status: string): string {
  const cleaned = status.trim().replace(/[_-]+/g, ' ')
  if (cleaned.length === 0) return 'Unknown'
  return cleaned
    .split(' ')
    .map(w => w.charAt(0).toUpperCase() + w.slice(1).toLowerCase())
    .join(' ')
}

function statusTone(status: string, hadFailures: boolean): Tone {
  const s = status.trim().toLowerCase()
  if (s === 'failed' || s === 'error') return 'critical'
  if (hadFailures) return 'warning'
  if (s === 'cancelled' || s === 'canceled' || s.startsWith('rolled')) {
    return 'neutral'
  }
  return 'normal'
}

/** `{ main: '0.3', coproc: '0.2' }` → `main → 0.3 · coproc → 0.2`. */
function targetsLabel(targets: Record<string, string>): string {
  const parts = Object.entries(targets).map(([proc, ver]) => `${proc} → ${ver}`)
  return parts.length > 0 ? parts.join(' · ') : 'no targets'
}

export interface RolloutRowVm {
  readonly id: string
  readonly statusLabel: string
  readonly tone: Tone
  readonly active: boolean
  /** 0–100 overall firmware progress. */
  readonly progressPct: number
  readonly devicesLabel: string
  readonly stageLabel: string | null
  readonly targetsLabel: string
  readonly failuresLabel: string | null
}

export interface FirmwareRolloutViewModel {
  readonly isEmpty: boolean
  readonly activeCount: number
  readonly totalCount: number
  /** The line under the title, or null with no rollouts: the card's empty
   * line already says so, and saying it twice reads as two facts. */
  readonly summaryLabel: string | null
  readonly rows: readonly RolloutRowVm[]
}

function toRow(r: RolloutInput): RolloutRowVm {
  const active = isActiveRolloutStatus(r.status)
  const failed = r.devicesFailed
  const stageLabel =
    r.totalStages > 1
      ? `Stage ${Math.min(r.currentStage + 1, r.totalStages)} of ${r.totalStages}`
      : null
  return {
    id: r.rolloutId,
    statusLabel: humanizeStatus(r.status),
    tone: statusTone(r.status, r.hadFailures),
    active,
    progressPct: Math.max(0, Math.min(100, Math.round(r.overallProgress))),
    devicesLabel: `${r.devicesCompleted}/${r.totalDevices} devices`,
    stageLabel,
    targetsLabel: targetsLabel(r.firmwareTargets),
    failuresLabel: failed > 0 ? `${failed} failed` : null,
  }
}

/** Max rollouts rendered in the card before it stops (glance, not a full list). */
const MAX_ROWS = 3

export function toFirmwareRolloutViewModel(
  rollouts: readonly RolloutInput[]
): FirmwareRolloutViewModel {
  const rows = rollouts.map(toRow)
  const activeCount = rows.filter(r => r.active).length
  // Active rollouts first, then the rest — both already newest-first from the API.
  const ordered = [
    ...rows.filter(r => r.active),
    ...rows.filter(r => !r.active),
  ].slice(0, MAX_ROWS)

  const summaryLabel =
    rollouts.length === 0
      ? null
      : activeCount > 0
        ? `${activeCount} in progress`
        : 'All rollouts complete'

  return {
    isEmpty: rollouts.length === 0,
    activeCount,
    totalCount: rollouts.length,
    summaryLabel,
    rows: ordered,
  }
}
