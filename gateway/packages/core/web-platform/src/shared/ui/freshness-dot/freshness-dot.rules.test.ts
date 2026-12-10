// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from 'vitest'
import { computeDotState, freshnessLabel } from './freshness-dot.rules'
import type { DotStateInputs, MeshCycle } from './freshness-dot.rules'
import type { FreshnessEntry } from '../../lib/freshness'

function mesh(overrides: Partial<MeshCycle> = {}): MeshCycle {
  return {
    label: 'Wi-SUN',
    color: 'green',
    replies: 100,
    targets: 100,
    ...overrides,
  }
}

function inputs(overrides: Partial<DotStateInputs> = {}): DotStateInputs {
  return {
    contact: null,
    meshes: [mesh()],
    ...overrides,
  }
}

function contact(overrides: Partial<FreshnessEntry> = {}): FreshnessEntry {
  return {
    key: 'device-contact',
    label: 'Sensor A1',
    color: 'green',
    ageLabel: '2s',
    drivesDot: true,
    ...overrides,
  } as FreshnessEntry
}

describe('computeDotState — the two scopes', () => {
  it('a device in view takes the dot, and its colour', () => {
    const result = computeDotState(
      inputs({ contact: contact({ color: 'yellow' }) })
    )

    expect(result.isDeviceScoped).toBe(true)
    expect(result.dots.map(dot => dot.color)).toEqual(['yellow'])
  })

  it('a healthy fleet cannot mask an offline device', () => {
    // The whole point of the device rule: on a device page, one device's
    // trouble is the only thing the dot is allowed to be about.
    const result = computeDotState(
      inputs({
        contact: contact({ color: 'gray', online: false }),
        meshes: [mesh({ color: 'green' })],
      })
    )

    expect(result.dots.map(dot => dot.color)).toEqual(['gray'])
  })

  it('with no device in view the mesh cycle carries the dot', () => {
    const result = computeDotState(
      inputs({ meshes: [mesh({ color: 'yellow' })] })
    )

    expect(result.isDeviceScoped).toBe(false)
    expect(result.dots.map(dot => dot.color)).toEqual(['yellow'])
  })

  it('each mesh has its own dot, and one mesh cannot colour the other', () => {
    const result = computeDotState(
      inputs({
        meshes: [
          mesh({ color: 'green' }),
          mesh({ label: 'Thread', color: 'red', replies: 0, targets: 3 }),
        ],
      })
    )

    expect(result.dots.map(dot => dot.color)).toEqual(['green', 'red'])
    expect(result.dots[1]?.ariaLabel).toBe(
      'Thread last poll cycle: 0 of 3 devices responded'
    )
  })

  it('a gateway running no mesh shows one grey dot', () => {
    const result = computeDotState(inputs({ meshes: [] }))

    expect(result.dots).toEqual([
      { color: 'gray', ariaLabel: 'Poll cycle: no mesh is running' },
    ])
  })

  it('the dot agrees with the panel it opens', () => {
    // The dot and its own popover must not be able to disagree — that is the
    // confusion the device rule already removed, and the fleet branch inherits
    // it rather than reintroducing a competing signal.
    for (const color of ['green', 'yellow', 'red', 'gray'] as const) {
      expect(
        computeDotState(inputs({ meshes: [mesh({ color })] })).dots[0]?.color
      ).toBe(color)
    }
  })
})

describe('computeDotState — spoken form', () => {
  it('names the device fact when a device is in view', () => {
    expect(
      computeDotState(
        inputs({ contact: contact({ color: 'gray', online: false }) })
      ).dots[0]?.ariaLabel
    ).toBe('Mesh: device offline')
  })

  it('tells an offline device apart from one never contacted', () => {
    // Both are grey; only the words can separate them.
    expect(
      computeDotState(
        inputs({ contact: contact({ color: 'gray', online: true }) })
      ).dots[0]?.ariaLabel
    ).toBe('Mesh: never contacted')
  })

  it('reports dropped polls with their budget', () => {
    const result = computeDotState(
      inputs({
        contact: contact({
          color: 'yellow',
          poll: { failedPolls: 2, maxFailedPolls: 3 },
        } as Partial<FreshnessEntry>),
      })
    )

    expect(result.dots[0]?.ariaLabel).toBe('Mesh: 2 of 3 polls dropped')
  })

  it('says a device has never been contacted rather than calling it healthy', () => {
    expect(
      computeDotState(inputs({ contact: contact({ color: 'gray' }) })).dots[0]
        ?.ariaLabel
    ).toBe('Mesh: never contacted')
  })

  it('counts each mesh cycle when no device is in view', () => {
    expect(
      computeDotState(inputs({ meshes: [mesh({ replies: 38, targets: 102 })] }))
        .dots[0]?.ariaLabel
    ).toBe('Wi-SUN last poll cycle: 38 of 102 devices responded')
  })

  it('distinguishes "nothing was asked" from "nothing answered"', () => {
    // A cycle with no targets is an idle loop, not an outage. Saying "0 of 0
    // responding" would read as the fleet having gone silent.
    expect(
      computeDotState(
        inputs({ meshes: [mesh({ replies: 0, targets: 0, color: 'gray' })] })
      ).dots[0]?.ariaLabel
    ).toBe('Wi-SUN poll cycle: no completed cycle yet')
  })
})

describe('freshnessLabel — the word beside the dot', () => {
  it('reads Live only while every dot is green', () => {
    expect(freshnessLabel([{ color: 'green', ariaLabel: 'a' }])).toBe('Live')
    expect(
      freshnessLabel([
        { color: 'green', ariaLabel: 'a' },
        { color: 'green', ariaLabel: 'b' },
      ])
    ).toBe('Live')
  })

  it('has no word for a yellow, red or grey dot, or for one of several', () => {
    for (const color of ['yellow', 'red', 'gray'] as const) {
      expect(freshnessLabel([{ color, ariaLabel: 'a' }])).toBeNull()
      expect(
        freshnessLabel([
          { color: 'green', ariaLabel: 'a' },
          { color, ariaLabel: 'b' },
        ])
      ).toBeNull()
    }
    expect(freshnessLabel([])).toBeNull()
  })
})
