// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A rollout (a direct update), as the screens show it. Pure.
 */

import {
  firmwareStatusDisplay,
  formatDeviceVersion,
  formatErrorCode,
  formatTargetsLabel,
  processorLabel,
  type ServedTargets,
  toProcessorDisplayStatus,
  type FirmwareStatusColor,
} from '../../../entities/firmware'
import type {
  DeviceRolloutResponse,
  ProcessorRolloutDetail,
  RolloutResponse,
  RolloutSummary,
} from '../../../shared/api/generated/types.gen'

export interface StatusView {
  readonly label: string
  readonly color: FirmwareStatusColor
}

type RolloutState = Pick<
  RolloutSummary,
  'status' | 'hadFailures' | 'awaitingApproval'
>

/** Still doing work, or able to: active (holding included) or paused. */
export function isLiveRollout(r: Pick<RolloutSummary, 'status'>): boolean {
  return r.status === 'active' || r.status === 'paused' || r.status === 'pending'
}

/** A rollout's state in words. "Active" alone hides a hold, so a hold says so. */
export function rolloutStatus(r: RolloutState): StatusView {
  if (r.status === 'active' && r.awaitingApproval) {
    return { label: 'Waiting for approval', color: 'yellow' }
  }
  switch (r.status) {
    case 'active':
      return { label: 'Updating', color: 'cyan' }
    case 'paused':
      return { label: 'Paused', color: 'yellow' }
    case 'pending':
      return { label: 'Scheduled', color: 'gray' }
    case 'completed':
      return r.hadFailures
        ? { label: 'Done, with failures', color: 'orange' }
        : { label: 'Done', color: 'green' }
    case 'failed':
      return { label: 'Failed', color: 'red' }
    case 'cancelled':
      return { label: 'Cancelled', color: 'gray' }
    default:
      return { label: r.status, color: 'gray' }
  }
}

function plural(n: number, one: string, many: string = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`
}

/** "2 of 3 nodes done · 1 failed". */
export function rolloutCountsLabel(
  r: Pick<RolloutSummary, 'devicesCompleted' | 'devicesFailed' | 'totalDevices'>
): string {
  const done = `${r.devicesCompleted} of ${plural(r.totalDevices, 'node')} done`
  return r.devicesFailed > 0 ? `${done} · ${r.devicesFailed} failed` : done
}

export interface RolloutCard {
  readonly id: string
  readonly title: string
  readonly status: StatusView
  readonly live: boolean
  readonly progress: number
  readonly countsLabel: string
  readonly createdAt: RolloutSummary['createdAt']
}

export function toRolloutCard(
  r: RolloutSummary,
  served: ServedTargets
): RolloutCard {
  return {
    id: r.rolloutId,
    title: formatTargetsLabel(r.firmwareTargets, ', ', served),
    status: rolloutStatus(r),
    live: isLiveRollout(r),
    progress: Math.max(0, Math.min(100, Math.round(r.overallProgress))),
    countsLabel: rolloutCountsLabel(r),
    createdAt: r.createdAt,
  }
}

/** One processor's step on one node. */
export interface StepRow {
  readonly processor: string
  readonly processorLabel: string
  /** "0.9 → 1.0", "envsensor 0.2.0 → envsensor 0.3.0", "→ envsensor 0.3.0". */
  readonly change: string
  readonly status: StatusView
  readonly progress: number
  /** The failure in words. */
  readonly error: string | null
  /** The gateway's own account of it, when it says more than the words. */
  readonly errorDetail: string | null
  /** "Retried once", "Retried 3 times" once a retry has happened. */
  readonly attempt: string | null
}

export interface DeviceRow {
  readonly id: string
  readonly name: string
  readonly status: StatusView
  readonly progress: number
  readonly failed: boolean
  readonly steps: readonly StepRow[]
}

function toStepRow(p: ProcessorRolloutDetail, served: ServedTargets): StepRow {
  const from = formatDeviceVersion(p.processor, p.fromVersion ?? p.currentVersion)
  const to = formatDeviceVersion(p.processor, p.targetVersion) ?? p.targetVersion
  const code = formatErrorCode(p.errorCode)
  const message =
    p.errorMessage && p.errorMessage !== code && p.errorMessage !== p.errorCode
      ? p.errorMessage
      : null
  return {
    processor: p.processor,
    processorLabel: processorLabel(p.processor, served),
    change: from ? `${from} → ${to}` : `→ ${to}`,
    status: firmwareStatusDisplay(toProcessorDisplayStatus(p)),
    progress: p.progressPercent,
    error: code ?? message,
    errorDetail: code ? message : null,
    attempt:
      p.retryCount === 0
        ? null
        : p.retryCount === 1
          ? 'Retried once'
          : `Retried ${p.retryCount} times`,
  }
}

/** The node rows, failures first, then by name. Only the rollout's targets show. */
export function toDeviceRows(
  devices: readonly DeviceRolloutResponse[],
  rollout: Pick<RolloutResponse, 'firmwareTargets'>,
  served: ServedTargets
): DeviceRow[] {
  const rows = devices.map(d => {
    const steps = d.processors
      .filter(p => p.processor in rollout.firmwareTargets)
      .map(p => toStepRow(p, served))
    const failed = d.overallStatus === 'failed'
    return {
      id: d.nodeId,
      name: d.name,
      status: firmwareStatusDisplay(d.overallStatus),
      progress: Math.round(d.overallProgress),
      failed,
      steps,
    }
  })
  return rows.sort((a, b) =>
    a.failed !== b.failed
      ? a.failed
        ? -1
        : 1
      : a.name.localeCompare(b.name, undefined, { numeric: true })
  )
}

export interface RolloutActions {
  readonly canPause: boolean
  readonly canResume: boolean
  readonly canCancel: boolean
  readonly canRetryFailed: boolean
  /** A finished rollout's failed nodes can be sent the same again, as a new rollout. */
  readonly canSendAgain: boolean
  readonly canApprove: boolean
}

export function rolloutActions(
  r: Pick<
    RolloutResponse,
    'status' | 'awaitingApproval' | 'devicesFailed'
  >
): RolloutActions {
  const live = r.status === 'active' || r.status === 'paused'
  return {
    canPause: r.status === 'active' && !r.awaitingApproval,
    canResume: r.status === 'paused',
    canCancel: live,
    // The gateway retries only a live rollout's failures.
    canRetryFailed: live && r.devicesFailed > 0,
    canSendAgain: !live && r.status !== 'pending' && r.devicesFailed > 0,
    canApprove: r.status === 'active' && r.awaitingApproval,
  }
}

/** The nodes a finished rollout failed, to send the same again. */
export function failedIds(rows: readonly DeviceRow[]): string[] {
  return rows.filter(r => r.failed).map(r => r.id)
}
