// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import { pickActiveSection } from './pick-active-section'

describe('pickActiveSection', () => {
  const ids = ['display', 'regional', 'location', 'mesh', 'alerts']

  it('returns first id when no section is intersecting', () => {
    expect(pickActiveSection(ids, new Set(), false)).toBe('display')
  })

  it('returns the intersecting section', () => {
    expect(pickActiveSection(ids, new Set(['location']), false)).toBe(
      'location'
    )
  })

  it('returns the last intersecting section when multiple are visible', () => {
    expect(pickActiveSection(ids, new Set(['location', 'mesh']), false)).toBe(
      'mesh'
    )
  })

  it('returns last id when at bottom of container', () => {
    expect(pickActiveSection(ids, new Set(['mesh']), true)).toBe('alerts')
  })

  it('returns last id when at bottom even if nothing intersects', () => {
    expect(pickActiveSection(ids, new Set(), true)).toBe('alerts')
  })

  it('returns empty string for empty ids array', () => {
    expect(pickActiveSection([], new Set(), false)).toBe('')
  })

  it('returns empty string for empty ids array even at bottom', () => {
    expect(pickActiveSection([], new Set(), true)).toBe('')
  })
})
