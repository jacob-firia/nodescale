// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import {
  buildNavContext,
  deriveBackTarget,
  withListState,
} from './navigation-context'

describe('deriveBackTarget', () => {
  it('falls back to the Site List root for an empty trail', () => {
    expect(deriveBackTarget([])).toBe('/assets')
  })

  it('returns the only element for a single-level trail', () => {
    expect(deriveBackTarget([{ label: 'Site Map', to: '/site-map' }])).toBe(
      '/site-map'
    )
  })

  it('returns the LAST element (immediate parent) for a 2-level trail', () => {
    expect(
      deriveBackTarget([
        { label: 'Firmware', to: '/firmware' },
        { label: 'Rollouts', to: '/firmware/rollouts' },
      ])
    ).toBe('/firmware/rollouts')
  })

  it('returns the deepest element for a 3-level trail', () => {
    expect(
      deriveBackTarget([
        { label: 'Alarms', to: '/alarms' },
        { label: 'History', to: '/alarms/history' },
        { label: 'N-3', to: '/alarms/history/wp-3' },
      ])
    ).toBe('/alarms/history/wp-3')
  })
})

describe('withListState', () => {
  const rolloutsContext = buildNavContext('/firmware', [
    { label: 'Firmware', to: '/firmware' },
    { label: 'Rollouts', to: '/firmware/rollouts' },
  ])

  it('appends the search string to the deepest crumb only', () => {
    const result = withListState(rolloutsContext, '?status=alarm&sort=name')
    expect(result.breadcrumbs).toEqual([
      { label: 'Firmware', to: '/firmware' },
      { label: 'Rollouts', to: '/firmware/rollouts?status=alarm&sort=name' },
    ])
    expect(result.fromSection).toBe('/firmware')
  })

  it('makes deriveBackTarget restore the list state', () => {
    const result = withListState(rolloutsContext, '?page=3')
    expect(deriveBackTarget(result.breadcrumbs)).toBe(
      '/firmware/rollouts?page=3'
    )
  })

  it('does not mutate the input context', () => {
    withListState(rolloutsContext, '?page=2')
    expect(rolloutsContext.breadcrumbs[1]?.to).toBe('/firmware/rollouts')
  })

  it('no-ops on an empty search string', () => {
    expect(withListState(rolloutsContext, '')).toBe(rolloutsContext)
    expect(withListState(rolloutsContext, '?')).toBe(rolloutsContext)
  })

  it('no-ops when the deepest crumb already carries a query string', () => {
    const preloaded = buildNavContext('/assets', [
      { label: 'Site List', to: '/assets?status=alarm' },
    ])
    expect(withListState(preloaded, '?sort=name')).toBe(preloaded)
  })
})
