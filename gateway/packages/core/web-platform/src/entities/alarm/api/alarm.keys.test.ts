// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from 'vitest'
import { alarmKeys } from './alarm.keys'

describe('alarmKeys', () => {
  it('all is the root key', () => {
    expect(alarmKeys.all).toEqual(['alarms'])
  })

  it('lists() extends all()', () => {
    expect(alarmKeys.lists()).toEqual(['alarms', 'list'])
  })

  it('list() with no params includes empty object', () => {
    expect(alarmKeys.list()).toEqual(['alarms', 'list', {}])
  })

  it('list() with params includes params in key', () => {
    const params = { page: 1, pageSize: 25 }
    expect(alarmKeys.list(params)).toEqual(['alarms', 'list', params])
  })

  it('details() extends all()', () => {
    expect(alarmKeys.details()).toEqual(['alarms', 'detail'])
  })

  it('detail(id) includes id', () => {
    expect(alarmKeys.detail('alarm_001')).toEqual([
      'alarms',
      'detail',
      'alarm_001',
    ])
  })

  it('counts() is a separate branch from lists()', () => {
    expect(alarmKeys.counts()).toEqual(['alarms', 'counts'])
    expect(alarmKeys.counts()[1]).not.toBe(alarmKeys.lists()[1])
  })

  it('countsByFilter() with no args includes empty object', () => {
    expect(alarmKeys.countsByFilter()).toEqual(['alarms', 'counts', {}])
  })

  it('countsByFilter() includes filters', () => {
    const filters = { nodeId: '42' }
    expect(alarmKeys.countsByFilter(filters)).toEqual([
      'alarms',
      'counts',
      filters,
    ])
  })

  it('lists() and details() are sibling branches', () => {
    expect(alarmKeys.lists()[1]).not.toBe(alarmKeys.details()[1])
  })
})
