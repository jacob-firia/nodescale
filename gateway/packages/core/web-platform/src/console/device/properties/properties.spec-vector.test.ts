// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The console against the spec's golden vector.
 *
 * `shared/spec/vectors/envsns.spec.json` is the one description of `spec.cbor`
 * that the bundle tool, the gateway and the SDK are each tested against. The
 * gateway serves a property's spec entry as its `hints` under the spec's own
 * field names (label, unit, decimals, min, max, enum), so the console reads
 * the vector's entries as hints directly. If the spec renames a field, or the
 * console stops reading one, this fails here rather than on a device page.
 */

import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

import type { PropertyHints } from '../../../shared/api/generated/types.gen'
import {
  editDecimals,
  featureSetLabel,
  formatValue,
  numberBounds,
  propertyLabel,
} from './properties.rules'

// src/console/device/properties → the package → core → packages → gateway
// → the repo root.
const VECTOR = resolve(
  dirname(fileURLToPath(import.meta.url)),
  '../../../../../../../../shared/spec/vectors/envsns.spec.json'
)

interface VectorSet {
  readonly label: string
  readonly props: Record<string, PropertyHints>
}

const vector = JSON.parse(readFileSync(VECTOR, 'utf-8')) as {
  readonly sets: Record<string, VectorSet | undefined>
}
const envsns = vector.sets.envsns
if (!envsns) throw new Error(`${VECTOR} has no envsns set`)
const set: VectorSet = envsns

/** The vector's entry for the property at `key`, as the console's hints. */
function hints(key: number): PropertyHints {
  const entry = set.props[String(key)]
  if (!entry) throw new Error(`the vector has no envsns property ${key}`)
  return entry
}

describe('the spec golden vector, read by the console', () => {
  it('names the set and its properties with the vector labels', () => {
    expect(
      featureSetLabel({
        name: 'envsns',
        hints: { label: set.label, help: null, alarms: null },
      })
    ).toBe('Environment')
    expect(propertyLabel({ name: 'tempC', hints: hints(1) })).toBe(
      'Air temperature'
    )
    expect(propertyLabel({ name: 'sampleS', hints: hints(4) })).toBe(
      'Sample interval'
    )
  })

  it('shows a measurement to its decimals, with its unit', () => {
    expect(formatValue(21.456, 'float', hints(1))).toBe('21.5 °C')
    expect(formatValue(48.6, 'float', hints(2))).toBe('49 %RH')
    expect(formatValue(300, 'uint16', hints(4))).toBe('300 s')
  })

  it('shows a state by its enum label', () => {
    expect(formatValue(1, 'uint8', hints(3))).toBe('Yes')
    expect(formatValue(0, 'bool', hints(5))).toBe('Off')
    expect(formatValue(true, 'bool', hints(5))).toBe('On')
  })

  it('bounds and rounds an edit by the vector range and decimals', () => {
    expect(numberBounds({ propType: 'float', hints: hints(6) })).toEqual({
      min: -40,
      max: 125,
    })
    expect(editDecimals('float', hints(6))).toBe(1)
    expect(numberBounds({ propType: 'uint16', hints: hints(4) })).toEqual({
      min: 1,
      max: 3600,
    })
  })

  it('carries the commission mark on the one setting the vector names', () => {
    expect(hints(4).commission).toBe(true)
    const marked = Object.entries(set.props).filter(
      ([, entry]) => entry.commission === true
    )
    expect(marked.map(([key]) => key)).toEqual(['4'])
  })
})
