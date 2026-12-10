// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from 'vitest'
import {
  computeFilterCounts,
  isCountableFilter,
  getCountField,
} from './data-table.filter-counts.rules'
import type {
  SelectFilterDefinition,
  SwitchFilterDefinition,
  TextFilterDefinition,
} from './data-table.filter.types'

// -- isCountableFilter --

describe('isCountableFilter', () => {
  it('returns true for select with showCounts', () => {
    const def: SelectFilterDefinition = {
      key: 'status',
      type: 'select',
      label: 'Status',
      options: [],
      showCounts: true,
    }
    expect(isCountableFilter(def)).toBe(true)
  })

  it('returns false for select without showCounts', () => {
    const def: SelectFilterDefinition = {
      key: 'status',
      type: 'select',
      label: 'Status',
      options: [],
    }
    expect(isCountableFilter(def)).toBe(false)
  })

  it('returns true for switch with showCounts', () => {
    const def: SwitchFilterDefinition = {
      key: 'faulted',
      type: 'switch',
      label: 'Faulted',
      showCounts: true,
    }
    expect(isCountableFilter(def)).toBe(true)
  })

  it('returns false for text filters', () => {
    const def: TextFilterDefinition = {
      key: 'search',
      type: 'text',
      label: 'Search',
    }
    expect(isCountableFilter(def)).toBe(false)
  })
})

// -- getCountField --

describe('getCountField', () => {
  it('uses countField when specified', () => {
    const def: SelectFilterDefinition = {
      key: 'status',
      type: 'select',
      label: 'Status',
      options: [],
      countField: 'nodeStatus',
    }
    expect(getCountField(def)).toBe('nodeStatus')
  })

  it('falls back to key when no countField', () => {
    const def: SelectFilterDefinition = {
      key: 'status',
      type: 'select',
      label: 'Status',
      options: [],
    }
    expect(getCountField(def)).toBe('status')
  })
})

// -- computeFilterCounts --

describe('computeFilterCounts', () => {
  const statusDef: SelectFilterDefinition = {
    key: 'nodeStatus',
    type: 'select',
    label: 'Status',
    options: [
      { value: undefined, label: 'All' },
      { value: 'alarm', label: 'Alarm' },
      { value: 'normal', label: 'Normal' },
    ],
    showCounts: true,
  }

  const switchDef: SwitchFilterDefinition = {
    key: 'isFaulted',
    type: 'switch',
    label: 'Faulted',
    showCounts: true,
    countField: 'isFaulted',
  }

  it('counts select filter options correctly', () => {
    const data = [
      { nodeStatus: 'alarm' },
      { nodeStatus: 'normal' },
      { nodeStatus: 'normal' },
      { nodeStatus: 'alarm' },
    ]

    const counts = computeFilterCounts([statusDef], data)
    expect(counts.nodeStatus).toEqual({ alarm: 2, normal: 2 })
  })

  it('initializes all options to zero', () => {
    const counts = computeFilterCounts([statusDef], [])
    expect(counts.nodeStatus).toEqual({ alarm: 0, normal: 0 })
  })

  it('skips "All" options (value undefined)', () => {
    const data = [{ nodeStatus: 'alarm' }]
    const counts = computeFilterCounts([statusDef], data)
    const keys = Object.keys(counts.nodeStatus!)
    expect(keys).not.toContain('undefined')
    expect(keys).not.toContain('')
  })

  it('counts switch filter true values', () => {
    const data = [
      { isFaulted: true },
      { isFaulted: false },
      { isFaulted: true },
    ]

    const counts = computeFilterCounts([switchDef], data)
    expect(counts.isFaulted).toEqual({ true: 2 })
  })

  it('handles boolean option values', () => {
    const boolDef: SelectFilterDefinition = {
      key: 'online',
      type: 'select',
      label: 'Connection',
      options: [
        { value: undefined, label: 'All' },
        { value: true, label: 'Online' },
        { value: false, label: 'Offline' },
      ],
      showCounts: true,
    }

    const data = [{ online: true }, { online: true }, { online: false }]

    const counts = computeFilterCounts([boolDef], data)
    expect(counts.online).toEqual({ true: 2, false: 1 })
  })

  it('ignores filters without showCounts', () => {
    const noCounts: SelectFilterDefinition = {
      key: 'status',
      type: 'select',
      label: 'Status',
      options: [{ value: 'alarm', label: 'Alarm' }],
    }
    const counts = computeFilterCounts([noCounts], [{ status: 'alarm' }])
    expect(counts).toEqual({})
  })

  it('handles empty data array', () => {
    const counts = computeFilterCounts([statusDef, switchDef], [])
    expect(counts.nodeStatus).toEqual({ alarm: 0, normal: 0 })
    expect(counts.isFaulted).toEqual({ true: 0 })
  })
})
