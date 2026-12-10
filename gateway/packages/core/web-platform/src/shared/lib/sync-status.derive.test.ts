// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The judged block → display contract.
 *
 * Two things are worth pinning here and they pull in opposite directions. The
 * marker must be identical across both forms, because a property that reads
 * one way on the device page and another in a table is the drift the
 * server-side judgment exists to end. The value must differ across forms,
 * because a control that stops showing what the operator asked for has thrown
 * away the only record of their intent, and a display that shows a desire as
 * if it were a reading is lying about the plant.
 */

import { describe, expect, it } from 'vitest'

import {
  deriveSyncDisplay,
  isConverged,
  type JudgedProperty,
} from './sync-status.derive'
import { Timestamp } from './timestamp'

const PENDING_SINCE = new Timestamp(1_700_000_000_000)

function block(overrides: Partial<JudgedProperty> = {}): JudgedProperty {
  return {
    desired: 18,
    reported: 12,
    syncStatus: 'pending',
    stuck: false,
    reason: null,
    isPersistent: true,
    undoValue: 12,
    pendingSince: PENDING_SINCE,
    errorMessage: null,
    ...overrides,
  }
}

describe('the five operator states', () => {
  it.each([
    ['synced', block({ syncStatus: 'synced' }), 'synced', 'Synced'],
    ['no status at all', block({ syncStatus: null }), 'synced', 'Synced'],
    ['pending', block(), 'pending', 'Pending'],
    ['sent', block({ syncStatus: 'sent' }), 'pending', 'Pending'],
    [
      'offline',
      block({ syncStatus: 'offline' }),
      'queued-offline',
      'Queued — offline',
    ],
    [
      'stuck by timeout',
      block({ stuck: true, reason: 'timeout' }),
      'stuck',
      'STUCK · timeout',
    ],
    [
      'stuck by refusal',
      block({ stuck: true, reason: 'refused' }),
      'stuck',
      'STUCK · refused',
    ],
    [
      'error',
      block({ syncStatus: 'error', errorMessage: 'nope' }),
      'error',
      'Write failed',
    ],
  ])('%s', (_name, input, state, label) => {
    const { marker } = deriveSyncDisplay(input, 'write')
    expect(marker.state).toBe(state)
    expect(marker.label).toBe(label)
  })

  it('resolves a state this build does not know to pending, never to synced', () => {
    // Both failure directions are wrong; only one is recoverable. A spurious
    // marker is resolved by looking again a poll later. A hidden divergence is
    // resolved by nothing.
    const { marker } = deriveSyncDisplay(
      block({ syncStatus: 'reticulating' as never }),
      'write'
    )
    expect(marker.state).toBe('pending')
  })

  it.each([
    ['synced', block({ syncStatus: 'synced', errorMessage: 'stale' })],
    ['pending', block({ errorMessage: 'stale' })],
    ['queued offline', block({ syncStatus: 'offline', errorMessage: 'stale' })],
  ])('does not carry an error message while %s', (_name, input) => {
    // The words explain why a write failed, so they belong to a state where
    // one did. The gateway keeps that true across three files today; stating
    // it here means no surface has to re-derive that chain to trust the marker.
    expect(deriveSyncDisplay(input, 'write').marker.errorMessage).toBeNull()
  })

  it.each([
    ['error', block({ syncStatus: 'error', errorMessage: 'nope' })],
    ['stuck', block({ stuck: true, reason: 'refused', errorMessage: 'nope' })],
  ])('carries the error message while %s', (_name, input) => {
    expect(deriveSyncDisplay(input, 'write').marker.errorMessage).toBe('nope')
  })

  it('does not carry a reason unless it is stuck', () => {
    // The gateway clears refused_code before it judges a successful poll, so a
    // reason outliving the stuck verdict would be reporting a resolved refusal.
    const { marker } = deriveSyncDisplay(block({ reason: 'refused' }), 'write')
    expect(marker.state).toBe('pending')
    expect(marker.reason).toBeNull()
  })
})

describe('convergence — the one condition surfaces go silent on', () => {
  it('is true only when the device is running what was asked for', () => {
    const synced = deriveSyncDisplay(block({ syncStatus: 'synced' }), 'write')
    expect(isConverged(synced.marker)).toBe(true)
  })

  it.each([
    ['pending', block()],
    ['sent', block({ syncStatus: 'sent' })],
    ['queued offline', block({ syncStatus: 'offline' })],
    ['stuck', block({ stuck: true, reason: 'timeout' })],
    ['write failed', block({ syncStatus: 'error', errorMessage: 'nope' })],
  ])('is false while %s, so the surface must say something', (_name, input) => {
    expect(isConverged(deriveSyncDisplay(input, 'write').marker)).toBe(false)
  })
})

describe('which value leads', () => {
  it('a write surface keeps showing what the operator asked for', () => {
    // Swapping to the device value after some polls, with nothing on screen to
    // say so, would make a write that never landed indistinguishable from a
    // write never made.
    expect(deriveSyncDisplay(block(), 'write').displayValue).toBe(18)
  })

  it('a read surface shows what the device is actually running', () => {
    expect(deriveSyncDisplay(block(), 'read').displayValue).toBe(12)
  })

  it.each(['write', 'read'] as const)(
    'both forms show the same value once synced (%s)',
    form => {
      const synced = block({ syncStatus: 'synced', desired: 18, reported: 18 })
      expect(deriveSyncDisplay(synced, form).displayValue).toBe(18)
    }
  )

  it('a write surface falls back to reality when nothing was asked for', () => {
    expect(
      deriveSyncDisplay(block({ desired: null }), 'write').displayValue
    ).toBe(12)
  })

  it('a read surface has no opinion when the device has never reported', () => {
    // Deliberately undefined rather than the desired value: the consumer falls
    // back to its own data instead of rendering an unconfirmed write as fact.
    expect(
      deriveSyncDisplay(block({ reported: null }), 'read').displayValue
    ).toBeUndefined()
  })
})

describe('a value nobody asked for is not a write', () => {
  /**
   * The gateway reads every RW_NV value off the device at boot and holds it as
   * desired, so a later device-side change registers as drift and gets
   * re-enforced. That capture is background reconciliation, not an operator's
   * request — and this grammar is the write journey, where "Pending" means
   * *your* change has not landed and STUCK is a red alarm on the same premise.
   * Spending either on a capture would put a permanent red row on an Overview
   * card for something no operator did.
   *
   * Found by a device kind's e2e suite: a technician's change at the box
   * disappeared from the config form and the Overview card showed a pending
   * transition back to the boot value.
   */
  const captured = () => block({ autoCaptured: true })

  it.each(['write', 'read'] as const)(
    'leads with what the device is running (%s)',
    form => {
      expect(deriveSyncDisplay(captured(), form).displayValue).toBe(12)
    }
  )

  it('says nothing — no state, no transition, no pending instant', () => {
    const { marker } = deriveSyncDisplay(captured(), 'write')
    expect(marker.state).toBe('synced')
    expect(marker.transition).toBeNull()
    expect(marker.pendingSince).toBeNull()
    expect(isConverged(marker)).toBe(true)
  })

  it.each([
    ['stuck', { stuck: true, reason: 'timeout' }],
    ['failed', { syncStatus: 'error' as const, errorMessage: 'nope' }],
    ['offline', { syncStatus: 'offline' as const }],
  ])('stays silent even when the block reads %s', (_name, overrides) => {
    const { marker } = deriveSyncDisplay(
      block({ autoCaptured: true, ...overrides }),
      'write'
    )
    expect(marker.state).toBe('synced')
  })

  it('cannot mute an operator write, because a write clears the flag', () => {
    // Server-side invariant, restated here so a change to it fails loudly:
    // every accepted write builds a fresh state with auto_captured=False.
    const written = block({ autoCaptured: false })
    expect(deriveSyncDisplay(written, 'write').marker.state).toBe('pending')
    expect(deriveSyncDisplay(written, 'write').displayValue).toBe(18)
  })
})

describe('the defect this replaces cannot recur', () => {
  /**
   * The live defect: while a write was unconverged the frontend showed the
   * device's value with nothing on screen to say so, which made "the write
   * never landed" and "the write was never made" look identical. Stated as a
   * prohibition over every diverged shape rather than as example rows, because
   * the failure was never one state — it was the *absence* of a marker, and an
   * example-shaped test only forbids the examples someone thought to write.
   */
  const DIVERGED: ReadonlyArray<readonly [string, JudgedProperty]> = [
    ['pending', block()],
    ['sent', block({ syncStatus: 'sent' })],
    ['queued offline', block({ syncStatus: 'offline' })],
    ['stuck by timeout', block({ stuck: true, reason: 'timeout' })],
    ['stuck by refusal', block({ stuck: true, reason: 'refused' })],
    ['write failed', block({ syncStatus: 'error', errorMessage: 'nope' })],
    ['one-shot', block({ isPersistent: false })],
    ['no undo seed', block({ undoValue: null })],
    ['never reported', block({ reported: null })],
  ]

  it.each(DIVERGED)(
    'a write surface never silently shows reality instead of intent (%s)',
    (_name, input) => {
      const { displayValue, marker } = deriveSyncDisplay(input, 'write')
      expect(displayValue).toBe(input.desired)
      expect(marker.state).not.toBe('synced')
    }
  )

  it.each(DIVERGED)(
    'a read surface never passes intent off as reality (%s)',
    (_name, input) => {
      const { displayValue, marker } = deriveSyncDisplay(input, 'read')
      expect(displayValue).not.toBe(input.desired)
      expect(marker.state).not.toBe('synced')
    }
  )

  it.each(DIVERGED)(
    'the divergence is always legible, on both forms (%s)',
    (_name, input) => {
      // Whatever else differs, the operator can always see both values and
      // how long it has been that way. This is the part that was missing.
      for (const form of ['write', 'read'] as const) {
        const { marker } = deriveSyncDisplay(input, form)
        expect(marker.transition).not.toBeNull()
        expect(marker.pendingSince).not.toBeNull()
        expect(marker.label).toBeTruthy()
      }
    }
  )
})

describe('the transition', () => {
  it('carries reality first and the destination second while they disagree', () => {
    const { marker } = deriveSyncDisplay(block(), 'read')
    expect(marker.transition).toEqual({ from: 12, to: 18 })
  })

  it('is gone once the two agree', () => {
    const { marker } = deriveSyncDisplay(
      block({ syncStatus: 'synced', reported: 18 }),
      'read'
    )
    expect(marker.transition).toBeNull()
  })
})

describe('the marker is the same on both forms', () => {
  it.each([
    ['pending', block()],
    ['queued offline', block({ syncStatus: 'offline' })],
    ['stuck', block({ stuck: true, reason: 'timeout' })],
    ['synced', block({ syncStatus: 'synced' })],
  ])('%s', (_name, input) => {
    expect(deriveSyncDisplay(input, 'write').marker).toEqual(
      deriveSyncDisplay(input, 'read').marker
    )
  })
})

describe('the pending instant', () => {
  it('rides the marker unformatted', () => {
    // Formatting here would bake a relative age into a value that is rendered
    // live; the surface formats it at render.
    expect(deriveSyncDisplay(block(), 'write').marker.pendingSince).toBe(
      PENDING_SINCE
    )
  })

  it('is dropped once synced', () => {
    expect(
      deriveSyncDisplay(block({ syncStatus: 'synced' }), 'write').marker
        .pendingSince
    ).toBeNull()
  })
})

describe('freshness rides along', () => {
  it('is passed through when the surface publishes it', () => {
    expect(
      deriveSyncDisplay(block({ quality: 'stale' }), 'write').marker.quality
    ).toBe('stale')
  })

  it('is undefined on a surface that carries it per node instead', () => {
    // The fleet read states it once per node, so its blocks do not have it and
    // the primitive must not invent a value.
    expect(deriveSyncDisplay(block(), 'write').marker.quality).toBeUndefined()
  })
})

describe('a non-persistent property', () => {
  it('gets the same treatment — the server already refused to call it stuck', () => {
    // One-shot writes never ride a second poll, so the gateway's judgment can
    // never return stuck for them. The primitive does not re-check that; a
    // second copy of the rule is how the two could disagree.
    const oneShot = block({ isPersistent: false, stuck: false })
    const { marker } = deriveSyncDisplay(oneShot, 'write')
    expect(marker.state).toBe('pending')
  })
})

