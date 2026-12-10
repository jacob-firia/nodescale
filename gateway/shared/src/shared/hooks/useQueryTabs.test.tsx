// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import type { ReactNode } from 'react'
import { act, renderHook } from '@testing-library/react'
import { MemoryRouter, useLocation } from 'react-router-dom'

import { useQueryTabs } from './useQueryTabs'

const TABS = [
  { value: 'overview', label: 'Overview' },
  { value: 'operations', label: 'Operations' },
  { value: 'logging', label: 'Logging' },
] as const

function wrapperFor(initialEntries: string[]) {
  return function Wrapper({ children }: { children: ReactNode }) {
    return (
      <MemoryRouter initialEntries={initialEntries}>{children}</MemoryRouter>
    )
  }
}

/** Reads the active tab AND the live location so tests can assert the URL. */
function useTabsWithLocation(initialEntries: string[]) {
  return renderHook(
    () => {
      const tabs = useQueryTabs(TABS)
      const location = useLocation()
      return { ...tabs, search: location.search }
    },
    { wrapper: wrapperFor(initialEntries) }
  )
}

describe('useQueryTabs', () => {
  it('defaults to the first tab when ?tab= is absent', () => {
    const { result } = useTabsWithLocation(['/g/ridgeline-b'])
    expect(result.current.activeTab).toBe('overview')
  })

  it('reads the active tab from the ?tab= query param', () => {
    const { result } = useTabsWithLocation(['/g/ridgeline-b?tab=operations'])
    expect(result.current.activeTab).toBe('operations')
  })

  it('falls back to the default tab for an unknown ?tab= value', () => {
    const { result } = useTabsWithLocation(['/g/ridgeline-b?tab=bogus'])
    expect(result.current.activeTab).toBe('overview')
  })

  it('onTabChange writes ?tab= for a non-default tab', () => {
    const { result } = useTabsWithLocation(['/g/ridgeline-b'])
    act(() => result.current.onTabChange('logging'))
    expect(result.current.activeTab).toBe('logging')
    expect(result.current.search).toBe('?tab=logging')
  })

  it('onTabChange DROPS the param when returning to the default tab (clean URL)', () => {
    const { result } = useTabsWithLocation(['/g/ridgeline-b?tab=operations'])
    act(() => result.current.onTabChange('overview'))
    expect(result.current.activeTab).toBe('overview')
    expect(result.current.search).toBe('')
  })

  it('preserves other query params when switching tabs', () => {
    const { result } = useTabsWithLocation(['/g/ridgeline-b?highlight=42'])
    act(() => result.current.onTabChange('operations'))
    const params = new URLSearchParams(result.current.search)
    expect(params.get('highlight')).toBe('42')
    expect(params.get('tab')).toBe('operations')
  })

  it('supports a custom param key', () => {
    const { result } = renderHook(
      () => {
        const tabs = useQueryTabs(TABS, { param: 'view' })
        const location = useLocation()
        return { ...tabs, search: location.search }
      },
      { wrapper: wrapperFor(['/g/ridgeline-b?view=logging']) }
    )
    expect(result.current.activeTab).toBe('logging')
  })
})
