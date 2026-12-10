// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, test, expect, beforeEach } from 'vitest'

import {
  registerSettingsSection,
  getSettingsSections,
  clearSettingsSections,
} from './settings-section-slots'
import type { SettingsSection } from '../../device-registry/contract'

const Noop = () => null

function section(over: Partial<SettingsSection> = {}): SettingsSection {
  return {
    id: 'a',
    label: 'A',
    icon: Noop,
    component: Noop,
    group: 'Infrastructure',
    ...over,
  }
}

beforeEach(clearSettingsSections)

describe('settings section slots', () => {
  test('an unregistered group is empty', () => {
    expect(getSettingsSections('Infrastructure')).toEqual([])
  })

  test('returns sections registered for the requested group', () => {
    registerSettingsSection(section())
    expect(getSettingsSections('Infrastructure').map(s => s.id)).toEqual(['a'])
  })

  test('does not leak a section across groups', () => {
    registerSettingsSection(section({ group: 'System' }))
    expect(getSettingsSections('Infrastructure')).toEqual([])
  })

  test('registering the same id twice replaces rather than duplicates', () => {
    registerSettingsSection(section({ label: 'first' }))
    registerSettingsSection(section({ label: 'second' }))

    const found = getSettingsSections('Infrastructure')
    expect(found).toHaveLength(1)
    expect(found[0]?.label).toBe('second')
  })

  test('sorts by order, and keeps registration order within a tie', () => {
    registerSettingsSection(section({ id: 'late', order: 10 }))
    registerSettingsSection(section({ id: 'tie-first' }))
    registerSettingsSection(section({ id: 'tie-second' }))
    registerSettingsSection(section({ id: 'early', order: -1 }))

    expect(getSettingsSections('Infrastructure').map(s => s.id)).toEqual([
      'early',
      'tie-first',
      'tie-second',
      'late',
    ])
  })
})
