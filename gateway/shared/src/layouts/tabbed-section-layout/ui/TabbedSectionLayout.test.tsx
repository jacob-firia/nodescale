// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { render, screen, cleanup } from '@testing-library/react'
import { MantineProvider } from '@mantine/core'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, describe, expect, test } from 'vitest'

import { TabbedSectionLayout } from './TabbedSectionLayout'

const TABS = [
  { value: 'list', label: 'Site List' },
  { value: 'map', label: 'Site Map' },
]

afterEach(() => cleanup())

describe('TabbedSectionLayout', () => {
  test('every tab names the content region it switches, and the region is mounted', () => {
    render(
      <MantineProvider>
        <MemoryRouter initialEntries={['/devices/list']}>
          <Routes>
            <Route
              path="/devices"
              element={<TabbedSectionLayout title="Devices" basePath="/devices" tabs={TABS} />}
            >
              <Route path="list" element={<p>the list</p>} />
            </Route>
          </Routes>
        </MemoryRouter>
      </MantineProvider>
    )

    const tabs = screen.getAllByRole('tab')
    expect(tabs).toHaveLength(2)
    const region = tabs[0]!.getAttribute('aria-controls')
    expect(region).toBeTruthy()
    for (const tab of tabs) expect(tab).toHaveAttribute('aria-controls', region)
    const content = document.getElementById(region!)
    expect(content).not.toBeNull()
    expect(content).toHaveTextContent('the list')
  })
})
