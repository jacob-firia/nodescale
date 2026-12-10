// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from 'vitest'
import { mergeClassNames } from './info-card.rules'

describe('mergeClassNames', () => {
  it('returns base class when no custom class provided', () => {
    expect(mergeClassNames('base')).toBe('base')
  })

  it('returns base class when custom is undefined', () => {
    expect(mergeClassNames('base', undefined)).toBe('base')
  })

  it('merges base and custom classes', () => {
    expect(mergeClassNames('base', 'custom')).toBe('base custom')
  })

  it('handles empty string custom class', () => {
    expect(mergeClassNames('base', '')).toBe('base')
  })

  it('returns empty string when base is undefined and no custom', () => {
    expect(mergeClassNames(undefined)).toBe('')
  })

  it('returns custom class when base is undefined', () => {
    expect(mergeClassNames(undefined, 'custom')).toBe('custom')
  })
})
