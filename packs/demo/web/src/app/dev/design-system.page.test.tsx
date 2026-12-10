// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The design-system page draws every specimen without a gateway: each one renders the real
 * component from props, so a specimen that needs a session or a provider the page does not have
 * fails here rather than as a blank region in the screen check. The page asks the gateway nothing:
 * outside the sign-in guard, a request refused for want of a session would send the visitor to sign
 * in.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import { QueryClient } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { AppProviders } from '../app'
import { DesignSystemPage } from './design-system.page'

/** The specimens the board's component list names, by the name each one carries on the page. */
const SPECIMENS = [
  'DataTable',
  'Device status · Identify',
  'ToneBadge',
  'Phone cards',
  'AlarmDetailContent',
  'Form controls',
  'ProfileMenu · RailDock',
  'Rail',
  'SetupChip · SetupStrip · TodoRow',
  'SecretOnce',
  'KeyStatus · RowActions',
]

function specimen(name: string): HTMLElement {
  const el = document.querySelector<HTMLElement>(`[data-ds-component="${name}"]`)
  if (!el) throw new Error(`no specimen named "${name}"`)
  return el
}

describe('the design-system page', () => {
  beforeEach(() => {
    // No gateway: every request fails.
    vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new TypeError('Failed to fetch'))))
  })
  afterEach(() => vi.unstubAllGlobals())

  it('draws each specimen with no gateway behind it', async () => {
    render(
      <AppProviders client={new QueryClient()}>
        <MemoryRouter>
          <DesignSystemPage />
        </MemoryRouter>
      </AppProviders>
    )
    await screen.findByRole('heading', { level: 1, name: 'Design system' })

    for (const name of SPECIMENS) expect(specimen(name)).toBeTruthy()
  })

  it('asks the gateway nothing', async () => {
    render(
      <AppProviders client={new QueryClient()}>
        <MemoryRouter>
          <DesignSystemPage />
        </MemoryRouter>
      </AppProviders>
    )
    await screen.findByRole('heading', { level: 1, name: 'Design system' })
    // The mesh badge's query settles on the next ticks; a request would be made by then.
    await new Promise((resolve) => setTimeout(resolve, 50))

    expect(fetch).not.toHaveBeenCalled()
  })

  it('draws the table with its toolbar and its open row tinted', async () => {
    render(
      <AppProviders client={new QueryClient()}>
        <MemoryRouter>
          <DesignSystemPage />
        </MemoryRouter>
      </AppProviders>
    )
    await screen.findByRole('heading', { level: 1, name: 'Design system' })
    const table = specimen('DataTable')

    expect(within(table).getByRole('button', { name: 'Open search' })).toBeTruthy()
    const tinted = [...table.querySelectorAll('tr')].filter(
      (tr) => tr.style.backgroundColor === 'var(--ct-color-row-selected)'
    )
    expect(tinted.map((tr) => tr.textContent)).toEqual([expect.stringContaining('Cold Storage A')])
  })

  it('draws Identify ready, identifying and offline, each named for what it does', async () => {
    render(
      <AppProviders client={new QueryClient()}>
        <MemoryRouter>
          <DesignSystemPage />
        </MemoryRouter>
      </AppProviders>
    )
    await screen.findByRole('heading', { level: 1, name: 'Design system' })
    const identify = within(specimen('Device status · Identify'))

    expect(identify.getAllByRole('button', { name: 'Identify Device' })).toHaveLength(2)
    expect(identify.getByRole('button', { name: 'Stop Identifying' }).getAttribute('aria-pressed')).toBe('true')
    expect(identify.getByRole('button', { name: 'Identify device (offline)' })).toHaveProperty('disabled', true)
  })
})
