// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'

import type {
  FeatureSetSchema,
  PropertyHints,
} from '../../../shared/api/generated/types.gen'
import { COMPILED, learnedAdvancedSchema } from '../../test-utils/device-fixtures'
import {
  derivePropertyAccess,
  editDecimals,
  editDisabledReason,
  editQueuedReason,
  featureSetLabel,
  filterFeatureSets,
  formatPropertyValue,
  formatValue,
  numberBounds,
  originLabel,
  propertyLabel,
  hasSchemaDrift,
  isWriteDisabledOffline,
  normalizeEditValue,
  toEditInitialValue,
  toFeatureSetCounts,
  toSetPropertyOutcome,
} from './properties.rules'
import { NODE_SET } from '../../../shared/config'

function hints(given: Partial<PropertyHints>): PropertyHints {
  return {
    bits: null,
    commission: null,
    decimals: null,
    enum: null,
    help: null,
    kind: null,
    label: null,
    max: null,
    min: null,
    unit: null,
    writable: null,
    ...given,
  }
}

describe('formatValue', () => {
  it('gives no text for a missing value, so the row draws its one dash', () => {
    expect(formatValue(null, 'uint8')).toBeNull()
    expect(formatValue(undefined, 'float')).toBeNull()
  })

  it('reads an unsigned all-ones value its range leaves out as not known', () => {
    const charge: PropertyHints = {
      bits: null,
      commission: null,
      decimals: 0,
      enum: null,
      help: null,
      kind: 'measurement',
      label: 'Battery charge',
      max: 100,
      min: 0,
      unit: '%',
      writable: null,
    }
    expect(formatValue(255, 'uint8', charge)).toBeNull()
    expect(formatValue(87, 'uint8', charge)).toBe('87 %')
    // Without a range that leaves it out, 255 is a value like any other.
    expect(formatValue(255, 'uint8')).toBe('255')
    // A name the spec gives the all-ones value wins over the rule.
    expect(
      formatValue(255, 'uint8', { ...charge, enum: { '255': 'Not measured' } })
    ).toBe('Not measured')
  })

  it('prints bools as words and floats to two places', () => {
    expect(formatValue(true, 'bool')).toBe('true')
    expect(formatValue(0, 'bool')).toBe('false')
    expect(formatValue(21.456, 'float')).toBe('21.46')
    expect(formatValue(7, 'uint16')).toBe('7')
    expect(formatValue('abc', 'byte_string')).toBe('abc')
  })

  it('prints text as itself, and an empty text as a pair of quotes', () => {
    expect(formatValue('envsensor@0.3.0', 'text')).toBe('envsensor@0.3.0')
    expect(formatValue('', 'text')).toBe('""')
  })

  it('drops the null padding of a sparse array', () => {
    expect(formatValue([1, null, 3, undefined], 'uint8_array')).toBe('1, 3')
  })

  it('lists numbers with commas, with the unit once at the end', () => {
    expect(formatValue([1, 6, 9, 64], 'uint8_array')).toBe('1, 6, 9, 64')
    expect(
      formatValue([-50, null], 'float_array', hints({ unit: 'dBm' }))
    ).toBe('-50 dBm')
    expect(
      formatValue(
        [-50, -61.25],
        'float_array',
        hints({ unit: 'dBm', decimals: 1 })
      )
    ).toBe('-50.0, -61.3 dBm')
  })

  it('reads an array with nothing in it, or an empty byte string, as no value', () => {
    expect(formatValue([null, null], 'uint8_array')).toBeNull()
    expect(formatValue('', 'byte_string')).toBeNull()
  })

  it('lists text elements without brackets or quotes', () => {
    expect(formatValue(['c4:f1:50:00:00:21', null], 'uint64_array')).toBe(
      'c4:f1:50:00:00:21'
    )
  })
})

describe('formatPropertyValue', () => {
  const axis = (name: string) =>
    ({ name, propType: 'int32', hints: null }) as const

  it("reads the node's latitude and longitude in degrees, to six places", () => {
    expect(formatPropertyValue(400995390, NODE_SET, axis('lat'))).toBe(
      '40.099539°'
    )
    expect(formatPropertyValue(-400244063, NODE_SET, axis('lon'))).toBe(
      '-40.024406°'
    )
  })

  it('leaves a property of the same name in another set alone', () => {
    expect(formatPropertyValue(400995390, 'gps', axis('lat'))).toBe('400995390')
  })
})

describe('derivePropertyAccess', () => {
  it('reads the access bits out of the enum', () => {
    expect(derivePropertyAccess('read')).toEqual({
      isReadable: true,
      isWritable: false,
      isPersistent: false,
      isVolatile: false,
    })
    expect(derivePropertyAccess('read_write_nv')).toEqual({
      isReadable: true,
      isWritable: true,
      isPersistent: true,
      isVolatile: false,
    })
    expect(derivePropertyAccess('write')).toMatchObject({
      isReadable: false,
      isWritable: true,
    })
    expect(derivePropertyAccess('read_vol')).toMatchObject({
      isVolatile: true,
      isPersistent: false,
    })
  })
})

describe('offline editing', () => {
  it('keeps only persistent properties editable offline', () => {
    expect(isWriteDisabledOffline('read_write', true)).toBe(false)
    expect(isWriteDisabledOffline('read_write', false)).toBe(true)
    expect(isWriteDisabledOffline('read_write_nv', false)).toBe(false)
  })

  it('says why an edit is off, or that it will queue', () => {
    const rw = { isWritable: true, access: 'read_write' as const }
    const nv = { isWritable: true, access: 'read_write_nv' as const }
    expect(
      editDisabledReason({ isWritable: false, access: 'read' }, true)
    ).toBe('Read-only property, editing unavailable')
    expect(editDisabledReason(rw, false)).toBe(
      'Device offline, editing unavailable'
    )
    expect(editDisabledReason(rw, true)).toBeNull()
    expect(editDisabledReason(nv, false)).toBeNull()
    expect(editQueuedReason('read_write_nv', false)).toBe(
      'Device offline, change will apply on reconnect'
    )
    expect(editQueuedReason('read_write_nv', true)).toBeNull()
    expect(editQueuedReason('read_write', false)).toBeNull()
  })
})

function featureSet(
  name: string,
  props: Array<[string, string, boolean]>
): FeatureSetSchema {
  return {
    name,
    key: 1,
    description: '',
    origin: COMPILED,
    hints: null,
    properties: props.map(([pname, description, isWritable], i) => ({
      name: pname,
      description,
      isWritable,
      key: i,
      access: isWritable ? 'read_write' : 'read',
      propType: 'uint8',
      initValue: null,
      hints: null,
    })),
  }
}

describe('filterFeatureSets', () => {
  const sets = [
    featureSet('envsns', [
      ['airTemp', 'Air temperature', false],
      ['tempHigh', 'High temperature alarm', true],
    ]),
    featureSet('net', [['rssi', 'Signal strength', false]]),
  ]

  it('keeps everything for a blank search', () => {
    expect(filterFeatureSets(sets, '  ')).toEqual(sets)
  })

  it('matches name or description, case-insensitively, and drops empty sets', () => {
    const out = filterFeatureSets(sets, 'TEMPERATURE')
    expect(out.map(fs => fs.name)).toEqual(['envsns'])
    expect(out[0]?.properties.map(p => p.name)).toEqual(['airTemp', 'tempHigh'])
    expect(filterFeatureSets(sets, 'signal')[0]?.name).toBe('net')
    expect(filterFeatureSets(sets, 'nothing')).toEqual([])
  })

  it('counts properties and writable ones', () => {
    expect(toFeatureSetCounts(sets[0]!.properties)).toEqual({
      propertyCount: 2,
      writableCount: 1,
    })
  })
})

describe('hasSchemaDrift', () => {
  it('is true only when the values name a set the schema lacks', () => {
    expect(hasSchemaDrift(['a', 'b'], ['a', 'b'])).toBe(false)
    expect(hasSchemaDrift(['a', 'b'], ['a'])).toBe(false)
    expect(hasSchemaDrift(['a'], ['a', 'c'])).toBe(true)
  })
})

describe('edit values', () => {
  it('starts from reported, then target, then zero', () => {
    expect(toEditInitialValue({ reported: 5, desired: 9 }, 'uint8')).toBe(5)
    expect(toEditInitialValue({ reported: null, desired: 9 }, 'uint8')).toBe(9)
    expect(toEditInitialValue(undefined, 'uint8')).toBe(0)
    expect(toEditInitialValue({ reported: '12' }, 'uint16')).toBe(12)
    expect(toEditInitialValue({ reported: 1 }, 'bool')).toBe(true)
    expect(toEditInitialValue(undefined, 'bool')).toBe(false)
  })

  it('starts a text edit from the string, or empty', () => {
    expect(toEditInitialValue({ reported: 'envsensor@0.3.0' }, 'text')).toBe(
      'envsensor@0.3.0'
    )
    expect(toEditInitialValue(undefined, 'text')).toBe('')
  })

  it('sends text as typed, empty included', () => {
    expect(normalizeEditValue('logger@1.0', 'text')).toBe('logger@1.0')
    expect(normalizeEditValue('', 'text')).toBe('')
    expect(normalizeEditValue('42', 'uint8')).toBe(42)
  })

  it('sends a number or a bool; an empty input is zero', () => {
    expect(normalizeEditValue(true)).toBe(true)
    expect(normalizeEditValue(3.5)).toBe(3.5)
    expect(normalizeEditValue('42')).toBe(42)
    expect(normalizeEditValue('')).toBe(0)
  })

  it('allows decimals only on float types', () => {
    expect(editDecimals('float')).toBe(2)
    expect(editDecimals('float_array')).toBe(2)
    expect(editDecimals('int32')).toBe(0)
  })
})

describe('toSetPropertyOutcome', () => {
  it('treats anything but queued as a refusal', () => {
    expect(
      toSetPropertyOutcome(
        { status: 'invalid', message: 'value out of range' },
        'tempHigh',
        'read_write_nv'
      )
    ).toEqual({ ok: false, message: 'value out of range' })
    expect(
      toSetPropertyOutcome({ status: 'error', message: '' }, 'x', 'read_write')
    ).toEqual({ ok: false, message: 'Failed to set x' })
  })

  it('confirms a target on a persistent property, a send otherwise', () => {
    expect(
      toSetPropertyOutcome(
        { status: 'queued', message: 'ok' },
        'tempHigh',
        'read_write_nv'
      )
    ).toEqual({ ok: true, message: 'Target set for tempHigh' })
    expect(
      toSetPropertyOutcome({ status: 'queued', message: 'ok' }, 'led', 'write')
    ).toEqual({ ok: true, message: 'Sent led to the device' })
  })
})

describe("learned sets' hints", () => {
  const climate = learnedAdvancedSchema().featureSets.climate!
  const [dew, interval, fan] = climate.properties as [
    (typeof climate.properties)[number],
    (typeof climate.properties)[number],
    (typeof climate.properties)[number],
  ]

  it("formats to the hint's decimals and unit, and names enum values", () => {
    expect(formatValue(9.256, 'float', dew.hints)).toBe('9.3 °C')
    expect(formatValue(30, 'uint16', interval.hints)).toBe('30 s')
    expect(formatValue(1, 'uint8', fan.hints)).toBe('On')
    expect(formatValue(7, 'uint8', fan.hints)).toBe('7')
    expect(formatValue(null, 'float', dew.hints)).toBeNull()
    expect(formatValue(21.456, 'float', null)).toBe('21.46')
  })

  it("labels the property and the set, and names a learned set's origin", () => {
    expect(propertyLabel(dew)).toBe('Dew point')
    expect(propertyLabel({ name: 'uptime', hints: null })).toBe('uptime')
    expect(featureSetLabel(climate)).toBe('Climate')
    expect(originLabel(climate.origin)).toBe('climate 0.2.0')
    expect(originLabel(COMPILED)).toBeNull()
  })

  it('bounds and rounds the editor from the hints', () => {
    expect(numberBounds(interval)).toEqual({ min: 5, max: 600 })
    expect(numberBounds({ propType: 'uint8', hints: null })).toEqual({ min: 0 })
    expect(numberBounds({ propType: 'float', hints: null })).toEqual({})
    expect(editDecimals('float', dew.hints)).toBe(1)
    expect(editDecimals('float', null)).toBe(2)
  })
})
