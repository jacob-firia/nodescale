// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, test } from 'vitest'

import { SETTING_GROUPS, fieldError, formatSetting } from './settings-form'

const field = (key: string) => {
  const found = SETTING_GROUPS.flatMap(g => g.fields).find(f => f.key === key)
  if (!found) throw new Error(key)
  return found
}

describe('the firmware settings form', () => {
  test('lists TFTP then multicast, the retry switch ahead of what it governs, every mesh on its own row', () => {
    expect(SETTING_GROUPS.map(g => g.title)).toEqual(['TFTP', 'Multicast'])
    expect(SETTING_GROUPS[0]?.fields.map(f => f.key)).toEqual([
      'maxConcurrent',
      'autoRetryEnabled',
      'maxRetries',
      'autoRetryDelaySec',
      'commitRejoinTimeoutSec',
    ])
    expect(SETTING_GROUPS[1]?.fields.map(f => f.key)).toEqual([
      'wisunRatePps',
      'threadRatePps',
      'wisunFragSize',
      'threadFragSize',
    ])
  })

  test('refuses what the gateway refuses', () => {
    expect(fieldError(field('threadRatePps'), 3.6)).toBeNull()
    expect(fieldError(field('threadRatePps'), 3.7)).toBe('Above 0, up to 3.6')
    expect(fieldError(field('wisunRatePps'), 0)).toBe('Above 0, up to 4')
    expect(fieldError(field('threadFragSize'), 642)).toBe('A multiple of 4')
    expect(fieldError(field('maxRetries'), 2.5)).toBe('A whole number')
    expect(fieldError(field('maxConcurrent'), Number.NaN)).toBe('Required')
  })

  test('shows a value with its unit', () => {
    expect(formatSetting(field('wisunRatePps'), 0.5)).toBe('0.5 packets/s')
    expect(formatSetting(field('autoRetryEnabled'), true)).toBe('On')
    expect(formatSetting(field('maxConcurrent'), 10)).toBe('10')
  })
})
