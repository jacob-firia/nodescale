// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import { resolveAlarmState } from './resolve-alarm-state'

describe('resolveAlarmState', () => {
  it('returns "active" when active and not acknowledged', () => {
    expect(resolveAlarmState({ active: true, acknowledged: false })).toBe(
      'active'
    )
  })

  it('returns "acknowledged" when active and acknowledged', () => {
    expect(resolveAlarmState({ active: true, acknowledged: true })).toBe(
      'acknowledged'
    )
  })

  it('returns "rtn" (return-to-normal) when not active and not acknowledged', () => {
    expect(resolveAlarmState({ active: false, acknowledged: false })).toBe(
      'rtn'
    )
  })

  it('returns "rtn" when not active and acknowledged (RTN takes precedence)', () => {
    // Once active=false the alarm has cleared; the display state is "RTN"
    // regardless of the acknowledged flag. Matches threshold-utils.rules.ts semantics.
    expect(resolveAlarmState({ active: false, acknowledged: true })).toBe('rtn')
  })
})
