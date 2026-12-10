// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import { REDACTED, anyRedacted, isRedacted } from './redacted'

describe('REDACTED', () => {
  it('is six bullets', () => {
    expect(REDACTED).toBe('••••••')
    expect([...REDACTED]).toHaveLength(6)
  })
})

describe('isRedacted', () => {
  it('is true only for the exact marker', () => {
    expect(isRedacted('••••••')).toBe(true)
    expect(isRedacted('•••••')).toBe(false)
    expect(isRedacted(' •••••• ')).toBe(false)
    expect(isRedacted('192.168.1.1')).toBe(false)
    expect(isRedacted('')).toBe(false)
    expect(isRedacted(null)).toBe(false)
    expect(isRedacted(undefined)).toBe(false)
    expect(isRedacted(0)).toBe(false)
  })
})

describe('anyRedacted', () => {
  it('finds the marker in a list', () => {
    expect(anyRedacted(['••••••'])).toBe(true)
    expect(anyRedacted(['10.0.0.1', '••••••'])).toBe(true)
    expect(anyRedacted(['10.0.0.1'])).toBe(false)
    expect(anyRedacted([])).toBe(false)
  })
})
