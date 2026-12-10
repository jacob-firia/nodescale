// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'

import type { ServedTargets } from './firmware-processor'
import { toFirmwareVersionRows } from './firmware-versions'

const TARGETS: ServedTargets = [
  { id: 'mainchip', label: 'Main chip', description: 'The core.', kind: 'image', applyOrder: 0 },
  { id: 'app', label: 'App', description: 'A bundle.', kind: 'bundle', applyOrder: 1 },
]

describe('toFirmwareVersionRows', () => {
  it('gives a row per served image target, by its label, in the served order', () => {
    expect(toFirmwareVersionRows({ mainchip: 1.5 }, TARGETS)).toEqual([
      { id: 'mainchip', label: 'Main chip', description: 'The core.', version: 1.5 },
    ])
  })

  it('shows a target the node has not reported as no version', () => {
    expect(toFirmwareVersionRows({}, TARGETS)[0]?.version).toBeNull()
    expect(toFirmwareVersionRows(undefined, TARGETS).map(r => r.id)).toEqual(['mainchip'])
  })

  it('without the list, gives a row per reported id', () => {
    expect(toFirmwareVersionRows({ radio: 0.4 }, [])).toEqual([
      { id: 'radio', label: 'RADIO', description: null, version: 0.4 },
    ])
  })
})
