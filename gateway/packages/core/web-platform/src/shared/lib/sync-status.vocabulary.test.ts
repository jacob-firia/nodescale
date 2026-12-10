// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The sync-state vocabulary: the display module's maps and wording, and the
 * sweep of the web platform's own source for state names the backend does not
 * have and for client-side confidence judgements. The sweep and its reasoning are in
 * `shared/test-utils/sync-vocabulary-sweep`; every package that renders sync
 * state runs it over its own source.
 *
 * Derive from `SyncStatusEnum` (generated) or from `sync-status.display`.
 */

import { describe, expect, it } from 'vitest'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { SyncStatusEnum } from '../api/generated/types.gen'
import {
  SYNC_DISPLAY_EXPLAINER,
  SYNC_DISPLAY_LABEL,
  SYNC_DISPLAY_TONE,
  SYNC_STATUS_EXPLAINER,
  SYNC_STATUS_EXPLAINER_ONE_SHOT,
  SYNC_STATUS_LABEL,
  SYNC_STATUS_LABEL_ONE_SHOT,
  SYNC_STATUS_TONE,
  syncStatusExplainer,
  syncStatusLabel,
  type SyncDisplayState,
  type SyncStatus,
} from './sync-status.display'
import {
  describeSyncVocabularySweep,
  RETIRED,
} from '../test-utils/sync-vocabulary-sweep'

const HERE = dirname(fileURLToPath(import.meta.url))

describeSyncVocabularySweep(join(HERE, '..', '..'))

describe('sync-state vocabulary', () => {
  it('keys its maps by exactly the generated vocabulary, no more', () => {
    // Record<SyncStatus, …> catches a *missing* key at compile time. A stale
    // extra key is the other half, and it is the one that bites at runtime:
    // IN_FLIGHT_STATUSES and FAILED_STATUSES are derived with
    // Object.keys(SYNC_STATUS_TONE), so a key the backend has retired would
    // keep being handed out as a live state long after the enum dropped it.
    const live = new Set(Object.values(SyncStatusEnum) as string[])
    for (const [name, map] of [
      ['SYNC_STATUS_TONE', SYNC_STATUS_TONE],
      ['SYNC_STATUS_LABEL', SYNC_STATUS_LABEL],
      ['SYNC_STATUS_EXPLAINER', SYNC_STATUS_EXPLAINER],
      ['SYNC_STATUS_LABEL_ONE_SHOT', SYNC_STATUS_LABEL_ONE_SHOT],
      ['SYNC_STATUS_EXPLAINER_ONE_SHOT', SYNC_STATUS_EXPLAINER_ONE_SHOT],
    ] as const) {
      const extra = Object.keys(map).filter(k => !live.has(k))
      expect(extra, `${name} has keys the enum does not`).toEqual([])
    }
  })

  it('gives every generated state a label, a tone, and an explanation', () => {
    // Record<SyncStatus, …> already makes the compiler enforce this; the
    // runtime check catches a state that exists in the generated enum but was
    // added to the maps as a differently-spelled key.
    for (const status of Object.values(SyncStatusEnum) as SyncStatus[]) {
      expect(SYNC_STATUS_LABEL[status], `label for ${status}`).toBeTruthy()
      expect(SYNC_STATUS_TONE[status], `tone for ${status}`).toBeTruthy()
      expect(
        SYNC_STATUS_EXPLAINER[status]?.body,
        `explanation for ${status}`
      ).toBeTruthy()
      expect(
        SYNC_STATUS_LABEL_ONE_SHOT[status],
        `one-shot label for ${status}`
      ).toBeTruthy()
      expect(
        SYNC_STATUS_EXPLAINER_ONE_SHOT[status]?.body,
        `one-shot explanation for ${status}`
      ).toBeTruthy()
    }
  })

  it('has retired every state the collapse removed', () => {
    // The source sweep is about mentions; this is about the enum the
    // backend actually ships. A regenerated client that brought one of these
    // back would mean the server had re-grown a state machine.
    const members = Object.values(SyncStatusEnum) as string[]
    for (const retired of RETIRED) {
      expect(members, `${retired} is back on the wire`).not.toContain(retired)
    }
  })

  it('names no cause in any operator-facing label', () => {
    // The gateway cannot tell a lost write from a lost response from a device
    // that changed the value, so no label may assert one. "Drift" did, and
    // sent people to inspect devices when the radio was the problem.
    for (const label of [
      ...Object.values(SYNC_STATUS_LABEL),
      ...Object.values(SYNC_STATUS_LABEL_ONE_SHOT),
      ...Object.values(SYNC_DISPLAY_LABEL),
    ]) {
      expect(label.toLowerCase()).not.toContain('drift')
    }
  })
})

describe('the operator display vocabulary', () => {
  const STATES: SyncDisplayState[] = [
    'synced',
    'pending',
    'queued-offline',
    'stuck',
    'error',
  ]

  it('gives every display state a label, a tone, and an explanation', () => {
    // The wire vocabulary is generated, so the compiler keeps its maps honest.
    // This one is hand-written on both sides, so the roster is written out
    // here: a state added to the union and forgotten in a map would otherwise
    // only surface as an undefined label on a screen.
    for (const state of STATES) {
      expect(SYNC_DISPLAY_LABEL[state], `label for ${state}`).toBeTruthy()
      expect(SYNC_DISPLAY_TONE[state], `tone for ${state}`).toBeTruthy()
      expect(
        SYNC_DISPLAY_EXPLAINER[state]?.body,
        `explanation for ${state}`
      ).toBeTruthy()
    }
  })

  it('keys its maps by exactly those states, no more', () => {
    for (const [name, map] of [
      ['SYNC_DISPLAY_LABEL', SYNC_DISPLAY_LABEL],
      ['SYNC_DISPLAY_TONE', SYNC_DISPLAY_TONE],
      ['SYNC_DISPLAY_EXPLAINER', SYNC_DISPLAY_EXPLAINER],
    ] as const) {
      expect(Object.keys(map).sort(), `${name} roster`).toEqual(
        [...STATES].sort()
      )
    }
  })
})

describe('picking the vocabulary by how the write behaves', () => {
  it('gives a one-shot command wording that promises no retry', () => {
    // The whole point of the split: the gateway sends an RW property once and
    // fails it on the next missed poll, so any wording about re-sending is a
    // claim about behaviour that does not exist.
    expect(syncStatusLabel('pending', false)).toBe('Sending…')
    expect(syncStatusLabel('error', false)).toBe('Not delivered')
    expect(syncStatusExplainer('pending', false).body).not.toContain('re-sent')
  })

  it('keeps the standing-instruction wording for a persistent write', () => {
    expect(syncStatusLabel('pending', true)).toBe(SYNC_STATUS_LABEL.pending)
    expect(syncStatusExplainer('pending', true)).toBe(
      SYNC_STATUS_EXPLAINER.pending
    )
  })

  it.each([
    ['null', null],
    ['undefined', undefined],
  ])('falls back to the persistent wording when persistence is %s', (_n, v) => {
    // Absence of an answer must never change what an operator reads — every
    // surface said the persistent words before the server could answer this.
    expect(syncStatusLabel('pending', v)).toBe(SYNC_STATUS_LABEL.pending)
    expect(syncStatusExplainer('pending', v)).toBe(
      SYNC_STATUS_EXPLAINER.pending
    )
  })

  it('agrees with the persistent map wherever the two say the same thing', () => {
    // Sent and offline are the same fact either way. They are duplicated so
    // both maps stay Record-complete, and this is what stops them drifting.
    for (const status of ['synced', 'sent', 'offline'] as SyncStatus[]) {
      expect(SYNC_STATUS_LABEL_ONE_SHOT[status]).toBe(SYNC_STATUS_LABEL[status])
    }
  })
})
