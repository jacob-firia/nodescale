// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The one place a sync state's meaning is written down.
 *
 * A surface that restates the vocabulary in its own words — a badge map, a
 * symbol map, a priority map, a hand-written union — drifts: an allowlist a
 * few states behind renders live states as "untracked", and the same state
 * carries different names on different screens.
 *
 * So meaning lives here (label, tone, explanation) and presentation stays with
 * each surface (colors, icons, symbols). Every map is declared as a
 * `Record<SyncStatusEnum, …>`, which makes the compiler the thing that notices
 * when a state is added or removed.
 */

import type { ExplainerContent } from '@iot/ui'
import { SyncStatusEnum } from '../api/generated/types.gen'

export type SyncStatus = SyncStatusEnum

/**
 * What a state means for the operator, stripped of presentation.
 *
 * - `confirmed` — the device echoed the value back.
 * - `in-flight` — we are still working on it; no action needed.
 * - `unreachable` — nothing can happen until the device comes back.
 * - `failed` — the write was rejected or gave up.
 */
export type SyncTone = 'confirmed' | 'in-flight' | 'unreachable' | 'failed'

export const SYNC_STATUS_TONE: Record<SyncStatus, SyncTone> = {
  synced: 'confirmed',
  pending: 'in-flight',
  sent: 'in-flight',
  offline: 'unreachable',
  error: 'failed',
}

/**
 * Short operator-facing names.
 *
 * These say what is true, not what we guess caused it. For `pending` the whole
 * supportable claim is that the target and the reported value differ and we are
 * still working on it — the reason could be the write, the response, or the
 * device, and the Explainer lists all three as possibilities.
 *
 * `pending` covers the entire life of an unconfirmed persistent write, not
 * just the moment before the first send: the value rides every poll until the
 * device echoes it, so "queued, not yet sent" would be false from the second
 * poll onward.
 */
export const SYNC_STATUS_LABEL: Record<SyncStatus, string> = {
  synced: 'Confirmed on device',
  pending: 'Not confirmed — re-sending',
  sent: 'Sent, awaiting response',
  offline: 'Device offline',
  error: 'Write failed',
}

/**
 * The same five states, for a write that is only ever sent once.
 *
 * A non-persistent (RW) property is a statement about *now*: the gateway puts
 * it on the next poll and, if that poll fails, fails the write outright. It is
 * never parked and never re-sent. So the persistent map above is not merely
 * differently-worded here, it is false — "Not confirmed — re-sending" claims a
 * retry loop that does not exist, and it claims it during the ordinary
 * five-second delivery window after pressing a button, when nothing has gone
 * wrong at all. That is what an operator saw on the Assets table every time
 * they pressed Identify.
 *
 * `pending` therefore says what is actually happening (the value is queued for
 * the next poll), and `error` drops the word "failed" for the more precise
 * "Not delivered" — the gateway never got it onto the mesh, which is a thing
 * the operator fixes by pressing the control again rather than by looking at
 * the device.
 */
export const SYNC_STATUS_LABEL_ONE_SHOT: Record<SyncStatus, string> = {
  synced: 'Confirmed on device',
  pending: 'Sending…',
  sent: 'Sent, awaiting response',
  offline: 'Device offline',
  error: 'Not delivered',
}

/** States where the write is still being driven toward the device. */
export const IN_FLIGHT_STATUSES: ReadonlySet<SyncStatus> = new Set(
  (Object.keys(SYNC_STATUS_TONE) as SyncStatus[]).filter(
    s => SYNC_STATUS_TONE[s] === 'in-flight'
  )
)

/** States where the write is not going to complete without something changing. */
export const FAILED_STATUSES: ReadonlySet<SyncStatus> = new Set(
  (Object.keys(SYNC_STATUS_TONE) as SyncStatus[]).filter(
    s => SYNC_STATUS_TONE[s] === 'failed'
  )
)

/** Every state the current build knows, derived from the generated enum. */
export const KNOWN_SYNC_STATUSES: ReadonlySet<SyncStatus> = new Set(
  Object.values(SyncStatusEnum)
)

export function parseSyncStatus(
  raw: string | null | undefined
): SyncStatus | null {
  if (!raw) return null
  return KNOWN_SYNC_STATUSES.has(raw as SyncStatus) ? (raw as SyncStatus) : null
}

export const SYNC_STATUS_EXPLAINER: Record<SyncStatus, ExplainerContent> = {
  synced: {
    title: 'Confirmed on device',
    body: 'The device reported this value back, so it holds what you asked for.',
  },
  pending: {
    title: 'Not confirmed — re-sending',
    body: 'The device has not reported this value back, so the gateway cannot say it took effect. It is re-sent on every poll for as long as the target stands — nothing is given up on, and no action is needed unless it persists.',
    causes: [
      'The write never reached the device (a poll was lost on the mesh).',
      'The device applied it but its reply never reached the gateway.',
      'The device changed the value itself, or refused it.',
    ],
  },
  sent: {
    title: 'Sent, awaiting response',
    body: 'The value went out on the mesh. The device has not answered yet.',
  },
  offline: {
    title: 'Device offline',
    body: 'The device has stopped answering polls. Persistent values wait here and are replayed when it rejoins; anything not persistent has to be re-sent by hand.',
  },
  error: {
    title: 'Write failed',
    body: 'The gateway could not accept or deliver this write. The message beside it says why.',
  },
}

/**
 * The one-shot counterparts. Same five states, none of them promising a retry.
 *
 * The `pending` entry is the one that matters: its persistent twin above spends
 * three bullet points explaining why a value keeps being re-sent, which for a
 * one-shot describes something the gateway will never do.
 */
export const SYNC_STATUS_EXPLAINER_ONE_SHOT: Record<
  SyncStatus,
  ExplainerContent
> = {
  synced: {
    title: 'Confirmed on device',
    body: 'The device reported this value back, so it holds what you asked for.',
  },
  pending: {
    title: 'Sending…',
    body: 'The command is queued for the next poll of this device, which happens every few seconds. It is sent once — this is the normal wait, not a sign that anything is wrong.',
  },
  sent: {
    title: 'Sent, awaiting response',
    body: 'The command went out on the mesh. The device has not answered yet.',
  },
  offline: {
    title: 'Device offline',
    body: 'The device has stopped answering polls, so this command cannot be delivered. It is not held for its return — send it again once the device is back.',
  },
  error: {
    title: 'Not delivered',
    body: 'The command did not reach the device and is not being retried. Press the control again to send a fresh one.',
  },
}

/**
 * Pick the vocabulary that matches how the write behaves.
 *
 * `isPersistent` is `null`/`undefined` whenever the caller cannot tell — a
 * summary field the server has not filled in. That falls back to the
 * persistent map, the wording for a write that rides every poll.
 */
export function syncStatusLabel(
  status: SyncStatus,
  isPersistent: boolean | null | undefined
): string {
  return isPersistent === false
    ? SYNC_STATUS_LABEL_ONE_SHOT[status]
    : SYNC_STATUS_LABEL[status]
}

export function syncStatusExplainer(
  status: SyncStatus,
  isPersistent: boolean | null | undefined
): ExplainerContent {
  return isPersistent === false
    ? SYNC_STATUS_EXPLAINER_ONE_SHOT[status]
    : SYNC_STATUS_EXPLAINER[status]
}

// ---------------------------------------------------------------------------
// The operator-facing display states
// ---------------------------------------------------------------------------

/**
 * What the operator is shown, as distinct from what the wire says.
 *
 * `SyncStatus` above is the gateway's own state. This is the smaller set an
 * operator is asked to hold, and the two are deliberately not the same shape:
 * `pending` splits by two facts the wire keeps separate (is the device
 * reachable, has the write been riding too long), and `sent` collapses into
 * `pending` because the difference between "on its way" and "not confirmed"
 * is not a difference an operator can act on.
 *
 * The set is fixed; the surfaces style each of these states.
 */
export type SyncDisplayState =
  | 'synced'
  | 'pending'
  | 'queued-offline'
  | 'stuck'
  | 'error'

/**
 * Short labels. `stuck` is the stem only — the reason word is data, so the
 * primitive composes `STUCK · timeout` rather than this map enumerating one
 * label per reason and going stale when a reason is added.
 */
export const SYNC_DISPLAY_LABEL: Record<SyncDisplayState, string> = {
  synced: 'Synced',
  pending: 'Pending',
  'queued-offline': 'Queued — offline',
  stuck: 'STUCK',
  error: 'Write failed',
}

export const SYNC_DISPLAY_TONE: Record<SyncDisplayState, SyncTone> = {
  synced: 'confirmed',
  pending: 'in-flight',
  'queued-offline': 'unreachable',
  stuck: 'failed',
  error: 'failed',
}

export const SYNC_DISPLAY_EXPLAINER: Record<
  SyncDisplayState,
  ExplainerContent
> = {
  synced: {
    title: 'Synced',
    body: 'The device reported this value back, so it holds what you asked for.',
  },
  pending: {
    title: 'Pending',
    body: 'You asked for a value the device has not reported back yet. The target rides every poll for as long as it stands — nothing is given up on, and nothing needs doing unless it lasts.',
    causes: [
      'The write has not reached the device yet (a poll can be lost on the mesh).',
      'The device applied it but its reply has not reached the gateway.',
    ],
  },
  'queued-offline': {
    title: 'Queued — offline',
    body: 'The device has stopped answering. The value is held at the gateway and sent when it rejoins. This state never escalates, however long it lasts: a silent device is not evidence of a problem with the write.',
  },
  stuck: {
    title: 'STUCK',
    body: 'The device is answering polls and has been given this value on every one of them, for longer than it should take. Something is refusing or losing it, and it will not resolve on its own.',
    causes: [
      'timeout — the device answers, but never reports the value back.',
      'refused — the device answered and declined the write.',
    ],
  },
  error: {
    title: 'Write failed',
    body: 'The gateway could not accept or deliver this write. The message beside it says why.',
  },
}
