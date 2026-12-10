// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Module pages in the reference application: a pack's routes mount inside the
 * signed-in shell and its nav items join the rail after the app's own, each
 * while its `visibleWhen` holds. Its own file because the pack is composed
 * before the app's router is first built, as `register-packs` does at boot,
 * and the router is built once per module graph.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { composeWebPack } from '@iot/web-platform'
import { App } from './app'

const ME = {
  username: 'admin',
  displayName: 'Admin',
  isAdmin: true,
  role: 'owner',
  can: [],
}

const SETTINGS = {
  gatewayLat: null,
  gatewayLng: null,
  locationSet: false,
  gatewayTimezone: 'UTC',
  siteName: '',
  siteNotes: null,
  temperatureUnit: 'C',
  lengthUnit: 'm',
  viewModelCacheEnabled: true,
}

const ANSWERS: Record<string, unknown> = {
  '/api/v1/auth/me': ME,
  '/api/v1/gateway/settings': SETTINGS,
}

function stubSignedIn(): void {
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string) => {
      const data = ANSWERS[url]
      const ok = data !== undefined
      return Promise.resolve({
        ok,
        status: ok ? 200 : 404,
        statusText: ok ? 'OK' : 'Not Found',
        headers: new Headers({ 'content-type': 'application/json' }),
        json: () =>
          Promise.resolve({
            meta: { requestId: 'r', timestamp: '2026-11-06T00:00:00Z' },
            data,
          }),
      })
    })
  )
}

// A made-up module: one page always listed, one for administrators, one whose
// condition never holds.
composeWebPack({
  id: 'acme',
  routes: [{ path: '/acme', element: <p>Acme page body</p> }],
  navSections: [
    {
      id: 'acme',
      label: 'Acme',
      items: [
        { path: '/acme', label: 'Acme' },
        {
          path: '/acme-admin',
          label: 'Acme Admin',
          visibleWhen: c => c.isAdmin,
        },
        { path: '/acme-never', label: 'Acme Never', visibleWhen: () => false },
      ],
    },
  ],
})

describe('demo shell with a module page', () => {
  beforeEach(stubSignedIn)
  afterEach(() => vi.unstubAllGlobals())

  it('lists the module items after its own, those whose condition holds', async () => {
    render(<App />)
    await screen.findByRole('link', { name: 'Acme Admin' })
    const rail = screen.getByRole('navigation', { name: 'Main navigation' })
    expect(
      within(rail)
        .getAllByRole('link')
        .map(l => l.textContent)
    ).toEqual([
      'Dashboard',
      'Site List',
      'Site Map',
      'Alarms',
      'Firmware',
      'Settings',
      'Users',
      'Connect an Agent',
      'Acme',
      'Acme Admin',
    ])
  })

  it('mounts the module route inside the signed-in shell', async () => {
    render(<App />)
    await userEvent.click(await screen.findByRole('link', { name: 'Acme' }))
    expect(await screen.findByText('Acme page body')).toBeInTheDocument()
    // Still in the shell: its rail is drawn beside the page.
    expect(
      screen.getByRole('navigation', { name: 'Main navigation' })
    ).toBeInTheDocument()
  })
})
