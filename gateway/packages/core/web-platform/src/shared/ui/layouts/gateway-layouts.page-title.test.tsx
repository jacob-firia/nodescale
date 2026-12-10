// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Both gateway page layouts name the browser tab "Page | App". A page that
 * uses either layout gets its tab title from the layout's `title`, so a
 * layout that stopped calling usePageTitle would leave every such page's tab
 * reading the app name alone, which the hook's own tests cannot see.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'

import { renderWithProviders } from '../../test-utils/render'
import { registerAppName } from '../../hooks/use-page-title'
import { SimplePageLayout } from './gateway-simple-page-layout'
import { TabbedSectionLayout } from './gateway-tabbed-section-layout'

// The freshness dot polls the gateway; the tab title does not depend on it.
vi.mock('../freshness-dot', async importOriginal => ({
  ...(await importOriginal<typeof import('../freshness-dot')>()),
  FreshnessDot: () => null,
}))

afterEach(() => {
  cleanup()
  registerAppName('')
  document.title = ''
})

describe('gateway page layouts', () => {
  it('the simple page layout titles the tab with the page and the app', () => {
    registerAppName('Field Console')
    renderWithProviders(
      <MemoryRouter>
        <SimplePageLayout title="Settings" />
      </MemoryRouter>
    )
    expect(document.title).toBe('Settings | Field Console')
  })

  it('the tabbed section layout titles the tab with the section and the app', () => {
    registerAppName('Field Console')
    renderWithProviders(
      <MemoryRouter initialEntries={['/alarms/active']}>
        <TabbedSectionLayout
          title="Alarms"
          basePath="/alarms"
          tabs={[{ value: 'active', label: 'Active' }]}
        />
      </MemoryRouter>
    )
    expect(document.title).toBe('Alarms | Field Console')
  })
})
