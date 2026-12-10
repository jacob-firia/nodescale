// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { render, screen, cleanup } from '@testing-library/react'
import { MantineProvider } from '@mantine/core'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, test } from 'vitest'

import { PageHeader } from './PageHeader'

const TABS = [
  { value: 'list', label: 'Site List' },
  { value: 'map', label: 'Site Map' },
]

function renderHeader(tabsControl?: string) {
  return render(
    <MantineProvider>
      <MemoryRouter>
        <PageHeader title="Devices" tabs={TABS} activeTab="list" onTabChange={() => {}} tabsControl={tabsControl} />
        <div id="devices-view" />
      </MemoryRouter>
    </MantineProvider>
  )
}

afterEach(() => cleanup())

describe('PageHeader tabs', () => {
  test('name the region they switch when given one', () => {
    renderHeader('devices-view')
    for (const tab of screen.getAllByRole('tab')) {
      expect(tab).toHaveAttribute('aria-controls', 'devices-view')
      expect(document.getElementById(tab.getAttribute('aria-controls')!)).not.toBeNull()
    }
  })

  test('keep their own panel ids when given none', () => {
    renderHeader()
    for (const tab of screen.getAllByRole('tab')) expect(tab.getAttribute('aria-controls')).not.toBe('devices-view')
  })
})
