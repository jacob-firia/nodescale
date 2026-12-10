// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A Node's Progress Through an Update, in Words
 *
 * Pure TypeScript: zero React, zero Zod, zero npm imports.
 *
 * The gateway reports each processor of each node in a rollout with a raw
 * status ("in_progress", "failed", ...), a progress percentage and an error
 * code. The operator reads finer steps than the raw status names: sent,
 * downloading, armed, rejoining, on trial. This module turns the one into the
 * other, and gives every step and every error code its words, so every app
 * that shows a rollout says the same thing.
 */

import { isAppProcessor } from './firmware-processor'

// Map machine-readable FirmwareErrorCode strings (matched 1:1 to the Python
// enum values in gateway-server's core/firmware/error_codes.py) to short
// human-readable labels. Unknown codes fall through unchanged so future enum
// additions still surface (snake_case is rough but informative).
const ERROR_CODE_LABELS: Readonly<Record<string, string>> = {
  bootloader_wedge: 'Chip stuck in its bootloader',
  timeout_stall: 'Update stalled (no progress)',
  timeout_trigger: 'No progress after request',
  device_offline: 'Device offline',
  trigger_failed: 'Failed to send trigger',
  cascade_failure: 'Skipped (prior processor failed)',
  device_rejected: 'Device rejected update',
  rollback_detected: 'Unexpected rollback detected',
  sync_error: 'Sync error',
  cancelled: 'Cancelled',
  commit_rejoin_timeout: 'Applied image, not back on the mesh yet',
  // Application bundles (processor app), from the node's app.err.
  app_unsupported: 'Node cannot run applications',
  bundle_not_found: 'Node could not fetch the bundle',
  bundle_rejected: 'Node rejected the bundle',
  app_trial_failed: 'Application failed its trial (rolled back)',
  node_reverted: 'New core never confirmed (the node put its previous core back)',
  awaiting_previous: 'Waiting: the node is fetching its previous core back',
  signature_refused: 'Signature refused (not signed by the key the node trusts)',
  app_crash_loop: 'Application crash-loops (safe hold runs)',
}

export function formatErrorCode(
  code: string | null | undefined
): string | null {
  if (!code) return null
  return ERROR_CODE_LABELS[code] ?? code
}

/**
 * The fields of a processor's rollout detail that decide its step. Each app's
 * own rollout type is a superset (the retry and commit stamps may be strings
 * or Timestamps: only their presence is read).
 */
export interface ProcessorProgressInput {
  readonly processor: string
  readonly status: string
  readonly progressPercent: number
  readonly errorCode?: string | null | undefined
  readonly targetAcked?: boolean | undefined
  readonly isRebooting?: boolean | undefined
  readonly nextRetryAt?: unknown
  /** Main-processor download-then-commit sub-phase: downloading | armed | committing. */
  readonly mainPhase?: string | null | undefined
  /** When the main-processor commit was written; with isRebooting this is a rejoin wait. */
  readonly commitSentAt?: unknown
}

/**
 * Display-only status synthesis (stall masking fix). Translates the raw
 * backend processor status into the finer-grained states the operator sees.
 * Precedence: applying-the-image (awaiting rejoin / rebooting) → self-applied chip hold
 * phases (armed / committing) → in-progress sub-states (sent / acknowledged /
 * downloading) → specific first-progress vs stall failures → generic retry wait
 * → raw status. The raw status still drives retry labels and progress colour.
 */
export function toProcessorDisplayStatus(p: ProcessorProgressInput): string {
  // An application bundle reports its own steps (app.sta), which the gateway
  // turns into fixed progress: 20 downloading, 40 verifying, 60 installing,
  // 80 on its trial run. There is no reboot and no commit phase.
  if (isAppProcessor(p.processor) && p.status === 'in_progress') {
    if (p.progressPercent >= 80) return 'app_trial'
    if (p.progressPercent >= 60) return 'installing'
    if (p.progressPercent >= 40) return 'verifying'
    if (p.progressPercent > 0) return 'downloading'
    return p.targetAcked ? 'acknowledged' : 'sent'
  }
  // The node's own chip applying a commit is rebooting AND rejoining the mesh, which on a
  // large mesh is much the longer half. Name the wait so it doesn't read as a
  // reboot that is taking suspiciously long.
  if (p.isRebooting) {
    return p.commitSentAt != null ? 'awaiting_rejoin' : 'rebooting'
  }
  if (p.status === 'in_progress' && p.mainPhase === 'armed') return 'armed'
  if (p.status === 'in_progress' && p.mainPhase === 'committing') return 'committing'
  if (p.status === 'in_progress') {
    if (p.progressPercent > 0) return 'downloading'
    return p.targetAcked ? 'acknowledged' : 'sent'
  }
  if (p.status === 'timed_out' || p.status === 'failed') {
    // A commit-phase wait that ran out is not a failed update: the node applied
    // its image and has not rejoined yet. It resumes on its own when it does.
    if (p.errorCode === 'commit_rejoin_timeout') return 'awaiting_rejoin'
    // First-progress timeout: the update never got going. Distinguish
    // "acknowledged but never downloaded" from "never even acknowledged".
    if (p.errorCode === 'timeout_trigger') {
      return p.targetAcked ? 'never_started' : 'no_acknowledgement'
    }
    // Progressed, then went quiet.
    if (p.errorCode === 'timeout_stall') return 'stalled'
    // Other retryable failures keep the reassuring "Awaiting retry" affordance
    // while a retry is scheduled.
    if (p.nextRetryAt != null) return 'awaiting_retry'
  }
  return p.status
}

/**
 * The colour family a step reads in, ISA-101 style: grey for nothing yet or
 * nothing to do, cyan/blue/indigo for work under way or a stable wait, yellow
 * for waiting on someone, orange for a stall, red for a failure, green done.
 */
export type FirmwareStatusColor =
  | 'gray'
  | 'cyan'
  | 'blue'
  | 'indigo'
  | 'green'
  | 'yellow'
  | 'orange'
  | 'red'

export interface FirmwareStatusDisplay {
  readonly label: string
  readonly color: FirmwareStatusColor
}

/**
 * Every status a rollout, a device or a processor step shows: the raw ones the
 * gateway sends and the steps {@link toProcessorDisplayStatus} synthesizes.
 */
const STATUS_DISPLAY: Readonly<Record<string, FirmwareStatusDisplay>> = {
  // Rollout and device statuses
  pending: { label: 'Pending', color: 'gray' },
  in_progress: { label: 'In Progress', color: 'cyan' },
  completed: { label: 'Completed', color: 'green' },
  failed: { label: 'Failed', color: 'red' },
  cancelled: { label: 'Cancelled', color: 'gray' },
  // Task statuses (aligned with the gateway's TaskStatus)
  triggered: { label: 'Triggered', color: 'cyan' },
  verifying: { label: 'Verifying', color: 'cyan' },
  skipped_offline: { label: 'Skipped (Offline)', color: 'red' },
  timed_out: { label: 'Timed Out', color: 'orange' },
  skipped: { label: 'Skipped', color: 'gray' },
  synced: { label: 'Synced', color: 'green' },
  updating: { label: 'Updating', color: 'cyan' },
  // Reboot resilience: device rebooting/rejoining the mesh (still in progress)
  rebooting: { label: 'Rebooting…', color: 'blue' },
  // Main-processor download-then-commit. The image is held while the node keeps running
  // its old firmware, so "Armed" is a stable resting state, not a transient.
  armed: { label: 'Armed — awaiting commit', color: 'indigo' },
  committing: { label: 'Committing…', color: 'blue' },
  // Applied the image and not yet back on the mesh. On a large mesh the Wi-SUN
  // rejoin is the longest step of the rollout, so this is normal progress and is
  // deliberately not coloured as a fault.
  awaiting_rejoin: { label: 'Rejoining mesh…', color: 'blue' },
  // A timed-out or failed processor with an automatic retry scheduled: amber
  // reads as "recovering", distinct from orange Timed Out and red Failed.
  awaiting_retry: { label: 'Awaiting retry', color: 'yellow' },
  // The trigger → download handshake makes the wait-to-start gap legible
  // instead of a bare "0%", and the timeout failures read honestly.
  sent: { label: 'Sent', color: 'blue' },
  acknowledged: { label: 'Acknowledged', color: 'indigo' },
  downloading: { label: 'Downloading', color: 'cyan' },
  never_started: { label: 'Never started', color: 'red' },
  no_acknowledgement: { label: 'No acknowledgement', color: 'red' },
  stalled: { label: 'Stalled', color: 'orange' },
  // A device behind an un-approved stage gate. Amber, not grey: nothing is
  // wrong, but nothing will happen either until an operator acts (ISA-101).
  held: { label: 'Held', color: 'yellow' },
  // Application bundles: the node unpacks the bundle into its slot, then runs
  // it on a trial before keeping it (a failed trial rolls back by itself).
  installing: { label: 'Installing', color: 'cyan' },
  app_trial: { label: 'On trial run', color: 'indigo' },
}

/** A status's words and colour; an unknown status reads as itself, grey. */
export function firmwareStatusDisplay(status: string): FirmwareStatusDisplay {
  return STATUS_DISPLAY[status] ?? { label: status, color: 'gray' }
}
