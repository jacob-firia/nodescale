// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from 'vitest'
import {
  parseAndValidateFilterValue,
  serializeFilterValue,
} from './data-table.filter-validation.rules'
import type {
  SelectFilterDefinition,
  TextFilterDefinition,
  SwitchFilterDefinition,
  ButtonGroupFilterDefinition,
} from './data-table.filter.types'

// -- Builders --

function textFilter(
  overrides?: Partial<TextFilterDefinition>
): TextFilterDefinition {
  return { key: 'search', type: 'text', label: 'Search', ...overrides }
}

function selectFilter(
  options: { value: unknown; label: string }[],
  overrides?: Partial<SelectFilterDefinition>
): SelectFilterDefinition {
  return {
    key: 'status',
    type: 'select',
    label: 'Status',
    options,
    ...overrides,
  }
}

function buttonGroupFilter(
  options: { value: unknown; label: string }[],
  overrides?: Partial<ButtonGroupFilterDefinition>
): ButtonGroupFilterDefinition {
  return {
    key: 'mode',
    type: 'button-group',
    label: 'Mode',
    options,
    ...overrides,
  }
}

function switchFilter(
  overrides?: Partial<SwitchFilterDefinition>
): SwitchFilterDefinition {
  return { key: 'faulted', type: 'switch', label: 'Faulted', ...overrides }
}

// -- parseAndValidateFilterValue --

describe('parseAndValidateFilterValue', () => {
  describe('null and empty values', () => {
    it('returns undefined for null', () => {
      expect(parseAndValidateFilterValue(textFilter(), null)).toBe(undefined)
    })

    it('returns undefined for empty string', () => {
      expect(parseAndValidateFilterValue(textFilter(), '')).toBe(undefined)
    })
  })

  describe('text filters', () => {
    it('returns the value as-is', () => {
      expect(parseAndValidateFilterValue(textFilter(), 'hello')).toBe('hello')
    })

    it('allows any string value', () => {
      expect(parseAndValidateFilterValue(textFilter(), '<script>')).toBe(
        '<script>'
      )
    })
  })

  describe('switch filters', () => {
    it('returns true for "true"', () => {
      expect(parseAndValidateFilterValue(switchFilter(), 'true')).toBe(true)
    })

    it('returns undefined for "false"', () => {
      expect(parseAndValidateFilterValue(switchFilter(), 'false')).toBe(
        undefined
      )
    })

    it('returns undefined for invalid values', () => {
      expect(parseAndValidateFilterValue(switchFilter(), 'yes')).toBe(undefined)
      expect(parseAndValidateFilterValue(switchFilter(), '1')).toBe(undefined)
    })
  })

  describe('select filters', () => {
    const options = [
      { value: undefined, label: 'All' },
      { value: 'alarm', label: 'Alarm' },
      { value: 'normal', label: 'Normal' },
    ]

    it('returns matching string option value', () => {
      expect(parseAndValidateFilterValue(selectFilter(options), 'alarm')).toBe(
        'alarm'
      )
    })

    it('returns undefined for invalid option value', () => {
      expect(
        parseAndValidateFilterValue(selectFilter(options), 'garbage')
      ).toBe(undefined)
    })

    it('returns undefined for "All" option value', () => {
      // The "All" option has value: undefined, which can't be matched from URL
      expect(
        parseAndValidateFilterValue(selectFilter(options), 'undefined')
      ).toBe(undefined)
    })
  })

  describe('select filters with boolean options', () => {
    const options = [
      { value: undefined, label: 'All' },
      { value: true, label: 'Online' },
      { value: false, label: 'Offline' },
    ]

    it('returns true for "true"', () => {
      expect(parseAndValidateFilterValue(selectFilter(options), 'true')).toBe(
        true
      )
    })

    it('returns false for "false"', () => {
      expect(parseAndValidateFilterValue(selectFilter(options), 'false')).toBe(
        false
      )
    })

    it('returns undefined for non-boolean string', () => {
      expect(parseAndValidateFilterValue(selectFilter(options), 'yes')).toBe(
        undefined
      )
    })
  })

  describe('select filters with number options', () => {
    const options = [
      { value: undefined, label: 'All' },
      { value: 1, label: 'Low' },
      { value: 2, label: 'Medium' },
      { value: 3, label: 'High' },
    ]

    it('returns matching number', () => {
      expect(parseAndValidateFilterValue(selectFilter(options), '2')).toBe(2)
    })

    it('returns undefined for non-matching number', () => {
      expect(parseAndValidateFilterValue(selectFilter(options), '99')).toBe(
        undefined
      )
    })

    it('returns undefined for non-numeric string', () => {
      expect(parseAndValidateFilterValue(selectFilter(options), 'abc')).toBe(
        undefined
      )
    })
  })

  describe('button-group filters', () => {
    const options = [
      { value: undefined, label: 'All' },
      { value: 'auto', label: 'Auto' },
      { value: 'manual', label: 'Manual' },
    ]

    it('returns matching option', () => {
      expect(
        parseAndValidateFilterValue(buttonGroupFilter(options), 'auto')
      ).toBe('auto')
    })

    it('returns undefined for invalid option', () => {
      expect(
        parseAndValidateFilterValue(buttonGroupFilter(options), 'invalid')
      ).toBe(undefined)
    })
  })
})

// -- serializeFilterValue --

describe('serializeFilterValue', () => {
  it('returns null for undefined', () => {
    expect(serializeFilterValue(undefined)).toBe(null)
  })

  it('returns null for null', () => {
    expect(serializeFilterValue(null)).toBe(null)
  })

  it('returns null for empty string', () => {
    expect(serializeFilterValue('')).toBe(null)
  })

  it('stringifies booleans', () => {
    expect(serializeFilterValue(true)).toBe('true')
    expect(serializeFilterValue(false)).toBe('false')
  })

  it('stringifies numbers', () => {
    expect(serializeFilterValue(42)).toBe('42')
  })

  it('passes through strings', () => {
    expect(serializeFilterValue('alarm')).toBe('alarm')
  })
})
