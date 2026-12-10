// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The one place the judged block becomes something to render.
 *
 * The gateway already decided everything there is to decide: what was asked,
 * what the device runs, whether it is reachable, and whether the write has
 * been riding too long to be ordinary. This module does no judging. It picks
 * which of the two values a given surface shows, and packages the rest into a
 * marker the surface can dress.
 *
 * **Why the frontend does not judge.** A rule that shows the operator's value
 * for a few polls and then silently swaps to the device's makes a write that
 * never landed look identical to one that was never made: the field simply
 * reads the old value again. So the frontend never decides for itself when to
 * stop believing a write — the marker is present for exactly as long as the
 * two values disagree, and it is the surface's job to show it.
 *
 * **Two forms, because two kinds of surface have opposite obligations.** A
 * control that the operator just used owns their intent: it must keep showing
 * what they asked for, or the UI throws away the only record of it. A display
 * that reports the field must show reality, or it lies about the plant. Both
 * get the same marker; they differ only in which value leads.
 */

import type { SyncStatusEnum } from '../api/generated/types.gen'
import {
  SYNC_DISPLAY_LABEL,
  type SyncDisplayState,
} from './sync-status.display'
import type { Timestamp } from './timestamp'

/**
 * The judged block, as both read surfaces serve it.
 *
 * A structural subset rather than either generated type, because the device
 * page (`PropertySyncInfo`) and the fleet read (`PropertyValueInfo`) publish
 * the same fields under the same names and a primitive tied to one of them
 * would have to be duplicated for the other.
 */
export interface JudgedProperty {
  // `desired` and `reported` are optional because the generated Zod schemas
  // type an `unknown` field as optional — a property nobody has asked to be
  // anything has no desired value at all, which is a real state and not a
  // modelling accident.
  readonly desired?: unknown
  readonly reported?: unknown
  readonly syncStatus: SyncStatusEnum | null
  readonly stuck: boolean
  readonly reason: string | null
  readonly isPersistent: boolean
  /**
   * The value the device last reported before the target was accepted. The
   * gateway sends it, and this type mirrors the payload, but nothing derives
   * from it: no surface offers an undo. Kept so the shape stays a faithful
   * description of the wire.
   */
  readonly undoValue?: unknown
  readonly pendingSince: Timestamp | null
  readonly errorMessage: string | null
  /**
   * Freshness of the evidence behind the verdict. Optional because
   * the fleet read carries it once per node rather than on each block — it is
   * a fact about the device, and a fleet payload that repeated it beside every
   * property would be mostly that field.
   */
  readonly quality?: 'good' | 'stale' | 'bad'
  /**
   * The desired value was read off the device at boot rather than asked for.
   *
   * Optional only because a caller may build a block by hand; both server
   * reads carry it. Absent is read as `false`, which is the safe direction:
   * it keeps a genuine operator write leading on a write surface.
   */
  readonly autoCaptured?: boolean
}

/** Which value leads, and therefore which obligation the surface has. */
export type SyncDisplayForm = 'write' | 'read'

export interface SyncMarker<T> {
  readonly state: SyncDisplayState
  /** `Synced` · `Pending` · `Queued — offline` · `STUCK · timeout` · `Write failed`. */
  readonly label: string
  /** `timeout` or `refused`, and only when stuck. */
  readonly reason: string | null
  /**
   * When the episode began. Null when nothing is pending. Formatting is the
   * surface's job — the age is rendered live, and a string baked in here would
   * be stale the moment it was built.
   */
  readonly pendingSince: Timestamp | null
  /**
   * Reality → destination, present only while the two disagree. The Config
   * tab's commissioned card reads `from` for the device's pre-write answer,
   * which the detail read cannot supply while a write is riding.
   */
  readonly transition: {
    readonly from: T | undefined
    readonly to: T | undefined
  } | null
  readonly errorMessage: string | null
  readonly quality: 'good' | 'stale' | 'bad' | undefined
}

export interface SyncDisplay<T> {
  /**
   * What to show. `undefined` means "no opinion" — the property is synced and
   * the device has never reported it, so the surface falls back to whatever it
   * already has rather than rendering a desire as if it were a reading.
   */
  readonly displayValue: T | undefined
  readonly marker: SyncMarker<T>
}

/**
 * Which of the five states the operator is in.
 *
 * An unrecognized wire state resolves to `pending`, not to `synced`. Both
 * failure directions were considered and only one is safe: calling an unknown
 * state pending shows a marker on a write that may in fact have landed, which
 * an operator resolves by looking again a poll later. Calling it synced hides
 * a divergence, which nothing resolves.
 */
function deriveState(block: JudgedProperty): SyncDisplayState {
  const status = block.syncStatus
  if (status === null || status === 'synced') return 'synced'
  // An auto-captured desired is not a write. The gateway reads every RW_NV
  // value off the device at boot so that a later device-side change registers
  // as drift and gets re-enforced; nobody asked for the captured value and
  // nobody is waiting on it. This grammar is the write journey — "Pending"
  // means *your* change has not landed, and STUCK is a red alarm on the same
  // premise. Spending either on background reconciliation would put a
  // permanent red row on an Overview card for something no operator did,
  // which is exactly the alarm-fatigue ISA-18.2 exists to prevent.
  // So a capture is silent, and reality leads. An operator write always
  // clears the flag server-side, so this can never mute a real write.
  if (block.autoCaptured) return 'synced'
  if (status === 'error') return 'error'
  if (status === 'offline') return 'queued-offline'
  return block.stuck ? 'stuck' : 'pending'
}

function deriveLabel(state: SyncDisplayState, reason: string | null): string {
  const stem = SYNC_DISPLAY_LABEL[state]
  return state === 'stuck' && reason ? `${stem} · ${reason}` : stem
}

/**
 * Whether the two facts agree — the one condition every write surface goes
 * silent on.
 *
 * Stated once and imported, rather than spelled `marker.state === 'synced'` at
 * each call site. Two surfaces asking the same question in their own words is
 * how one of them ends up answering it differently, and this particular
 * question decides whether an operator is shown anything at all.
 */
export function isConverged(
  marker: Pick<SyncMarker<unknown>, 'state'>
): boolean {
  return marker.state === 'synced'
}

/**
 * Turn one judged block into one surface's worth of display.
 *
 * `form` decides only which value leads. The marker itself — state, label,
 * transition — is identical across forms on purpose: a property that reads
 * stuck on the device page and merely pending in a table would be two
 * different accounts of one write, which is the class of drift the
 * server-side judgment exists to prevent.
 */
export function deriveSyncDisplay<T = unknown>(
  block: JudgedProperty,
  form: SyncDisplayForm
): SyncDisplay<T> {
  const state = deriveState(block)
  const converged = state === 'synced'

  const desired = (block.desired ?? undefined) as T | undefined
  const reported = (block.reported ?? undefined) as T | undefined

  const marker: SyncMarker<T> = {
    state,
    label: deriveLabel(state, block.reason),
    reason: state === 'stuck' ? block.reason : null,
    pendingSince: converged ? null : block.pendingSince,
    transition: converged ? null : { from: reported, to: desired },
    // A message explaining why a write failed only means anything in a state
    // where one did. The gateway currently keeps that true by construction —
    // `mark_error` is the only writer, `mark_synced` clears it, and the sole
    // in-place promotion to pending is guarded on SYNCED — but that is an
    // invariant held across three files, and a surface reading this marker
    // should not have to re-derive it. Same reasoning as `reason` above.
    errorMessage:
      state === 'error' || state === 'stuck' ? block.errorMessage : null,
    quality: block.quality,
  }

  // Converged means there is nothing for the operator to act on, so either
  // value serves and the fallback is only about which one the gateway happens
  // to hold. Reality first, because on an auto-captured block — which lands
  // here even while the two values disagree — `desired` is a number nobody
  // typed, and a control that showed it would erase a technician's change at
  // the box with no write of their own to explain it.
  if (converged) {
    return { displayValue: reported ?? desired, marker }
  }

  return {
    displayValue: form === 'write' ? (desired ?? reported) : reported,
    marker,
  }
}

