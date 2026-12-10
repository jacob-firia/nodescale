// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import { Timestamp } from '../timestamp'
import {
  DEVICE_STALE_AFTER_MS,
  computeFreshnessColor,
  computeFreshnessEntry,
} from './freshness.rules'
import type { FreshnessSource } from './freshness.types'

const NOW = 1_700_000_000_000

const source = (over: Partial<FreshnessSource> = {}): FreshnessSource => ({
  key: 'device-contact',
  label: 'Last contact',
  observedAt: new Timestamp(NOW - 5000),
  online: true,
  staleAfterMs: DEVICE_STALE_AFTER_MS,
  drivesDot: true,
  ...over,
})

describe('computeFreshnessColor', () => {
  it("takes the gateway's offline verdict verbatim, however fresh the stamp", () => {
    // The whole point: the UI never out-votes the gateway, and never invents
    // an offline call of its own from a client-side threshold.
    // Offline is grey, as on the device's status and in the cloud; red is
    // kept for a share of 60 % or less and for a mesh that is Down.
    expect(computeFreshnessColor(false, 0, 30_000)).toBe('gray')
    expect(computeFreshnessColor(false, 600_000, 30_000)).toBe('gray')
  })

  it('reports gray when the gateway has never observed the source', () => {
    expect(computeFreshnessColor(true, null, 30_000)).toBe('gray')
    expect(computeFreshnessColor(null, null, 30_000)).toBe('gray')
  })

  it('greens anything within the stale window', () => {
    expect(computeFreshnessColor(true, 0, 30_000)).toBe('green')
    expect(computeFreshnessColor(true, 30_000, 30_000)).toBe('green')
    // No `online` verdict (an external feed) still colors by age.
    expect(computeFreshnessColor(null, 1000, 30_000)).toBe('green')
  })

  it('ambers a reachable source that has gone quiet past the window', () => {
    expect(computeFreshnessColor(true, 30_001, 30_000)).toBe('yellow')
    expect(computeFreshnessColor(null, 900_000, 600_000)).toBe('yellow')
  })
})

describe('computeFreshnessEntry', () => {
  it('derives age, color, and both labels from the server timestamp', () => {
    const e = computeFreshnessEntry(source(), NOW)
    expect(e.ageMs).toBe(5000)
    expect(e.color).toBe('green')
    expect(e.ageLabel).toBe('5s ago')
    expect(e.absoluteLabel).not.toBeNull()
  })

  it('renders a never-observed source as Unknown, not as an age', () => {
    const e = computeFreshnessEntry(source({ observedAt: null }), NOW)
    expect(e.ageMs).toBeNull()
    expect(e.color).toBe('gray')
    expect(e.ageLabel).toBe('Unknown')
    expect(e.absoluteLabel).toBeNull()
  })

  it('greys an offline device and still reports the real age', () => {
    const e = computeFreshnessEntry(
      source({ online: false, observedAt: new Timestamp(NOW - 600_000) }),
      NOW
    )
    expect(e.color).toBe('gray')
    expect(e.ageLabel).toBe('10m ago')
  })

  it('clamps a future timestamp to zero age', () => {
    const e = computeFreshnessEntry(
      source({ observedAt: new Timestamp(NOW + 5000) }),
      NOW
    )
    expect(e.ageMs).toBe(0)
  })
})
