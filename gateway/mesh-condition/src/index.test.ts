// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import {
  MESH_FAIR_ABOVE_SHARE,
  MESH_HEALTHY_ABOVE_SHARE,
  MESH_RESETS_UNSTABLE_24H,
  MESH_VERDICT_LABEL,
  MESH_VERDICT_TONE,
  deriveMeshVerdict,
  fromWireInputs,
  gradeShare,
  isResetUnstable,
  type MeshHealthWireInputs,
  type MeshVerdictResult,
} from './index.js'
import scenarios from './scenarios.json' with { type: 'json' }

interface Scenario {
  name: string
  inputs: MeshHealthWireInputs
  expected: MeshVerdictResult
}

describe('gradeShare', () => {
  it.each([
    [1, 'healthy'],
    [0.91, 'healthy'],
    [0.9, 'fair'],
    [0.898, 'fair'],
    [0.61, 'fair'],
    [0.6, 'degraded'],
    [0, 'degraded'],
  ] as const)('grades %s as %s', (share, grade) => {
    expect(gradeShare(share)).toBe(grade)
  })

  it('grades the share, not a percentage rounded from it', () => {
    // 449 of 500 is 89.8%, which a UI prints as 90%. Still not healthy.
    expect(gradeShare(449 / 500)).toBe('fair')
    expect(gradeShare(451 / 500)).toBe('healthy')
  })
})

describe('isResetUnstable', () => {
  it('switches at three resets in 24 h', () => {
    expect(isResetUnstable(2)).toBe(false)
    expect(isResetUnstable(3)).toBe(true)
  })
})

describe('labels and tones', () => {
  it('names every verdict with the word the gateway badge shows', () => {
    expect(MESH_VERDICT_LABEL).toEqual({
      ok: 'Healthy',
      fair: 'Fair',
      degraded: 'Degraded',
      unstable: 'Unstable',
      down: 'Down',
      unknown: 'Unknown',
    })
  })

  it('gives every verdict a tone', () => {
    expect(Object.keys(MESH_VERDICT_TONE).sort()).toEqual(
      Object.keys(MESH_VERDICT_LABEL).sort()
    )
  })
})

describe('fromWireInputs', () => {
  it('reads a gateway that does not send no_route_to_mesh as having a route', () => {
    expect(
      fromWireInputs({
        registered: 1,
        online: 1,
        expected_down: 0,
        poll_success_pct: null,
        poller_health: 'ok',
        tx_wedge_active: false,
        reset_in_progress: false,
        reset_count_24h: 0,
        reset_downtime_ms_24h: 0,
        last_reset_trigger: null,
      }).noRouteToMesh
    ).toBe(false)
  })

  it('maps every snake_case wire key to its camelCase field', () => {
    expect(
      fromWireInputs({
        registered: 10,
        online: 8,
        expected_down: 1,
        poll_success_pct: 88.5,
        poller_health: 'ok',
        no_route_to_mesh: true,
        tx_wedge_active: true,
        reset_in_progress: true,
        reset_count_24h: 4,
        reset_downtime_ms_24h: 1234,
        last_reset_trigger: 'recvq_stall',
      })
    ).toEqual({
      registered: 10,
      online: 8,
      expectedDown: 1,
      pollSuccessPct: 88.5,
      pollerHealth: 'ok',
      noRouteToMesh: true,
      txWedgeActive: true,
      resetInProgress: true,
      resetCount24h: 4,
      resetDowntimeMs24h: 1234,
      lastResetTrigger: 'recvq_stall',
    })
  })
})

/**
 * scenarios.json is generated from the gateway server's build_mesh_health and
 * checked against it by the Python parity test. Running it here too is what
 * makes the two implementations one rule: a change to either that the other
 * does not make fails a suite.
 */
describe('deriveMeshVerdict matches build_mesh_health', () => {
  const all = scenarios as Scenario[]

  it('has scenarios to check', () => {
    expect(all.length).toBeGreaterThan(20)
  })

  it.each(all.map(s => [s.name, s] as const))('%s', (_name, scenario) => {
    expect(deriveMeshVerdict(fromWireInputs(scenario.inputs))).toEqual(
      scenario.expected
    )
  })
})

describe('deriveMeshVerdict words its sentences with the product noun', () => {
  const base = (scenarios as Scenario[]).find(s => s.expected.headline.includes(' devices '))

  it('uses the given noun where the gateway would', () => {
    expect(base).toBeDefined()
    if (!base) return
    const worded = deriveMeshVerdict(fromWireInputs(base.inputs), { deviceNoun: 'units' })
    expect(worded.headline).toBe(base.expected.headline.replace(' devices ', ' units '))
  })
})

/**
 * The gateway image does not ship this package, so the Python rule keeps its
 * own copy of the cut-offs. The Python parity test compares them from that
 * side; this compares them from this side, so a drift fails the JavaScript
 * CI step as well as the Python one.
 */
describe('the gateway server keeps the same cut-offs', () => {
  const python = readFileSync(
    new URL(
      '../../gateway-server/src/core/gateway/rules/build_mesh_health.py',
      import.meta.url
    ),
    'utf-8'
  )

  function pythonConstant(name: string): number {
    const match = new RegExp(`^${name}\\s*=\\s*([0-9.]+)\\s*$`, 'm').exec(
      python
    )
    if (!match?.[1])
      throw new Error(`${name} not found in build_mesh_health.py`)
    return Number(match[1])
  }

  it('REACHABLE_GREEN_ABOVE_PCT is the healthy share', () => {
    expect(pythonConstant('REACHABLE_GREEN_ABOVE_PCT')).toBe(
      MESH_HEALTHY_ABOVE_SHARE * 100
    )
  })

  it('REACHABLE_YELLOW_ABOVE_PCT is the fair share', () => {
    expect(pythonConstant('REACHABLE_YELLOW_ABOVE_PCT')).toBe(
      MESH_FAIR_ABOVE_SHARE * 100
    )
  })

  it('RESET_COUNT_UNSTABLE is the unstable reset count', () => {
    expect(pythonConstant('RESET_COUNT_UNSTABLE')).toBe(
      MESH_RESETS_UNSTABLE_24H
    )
  })
})
