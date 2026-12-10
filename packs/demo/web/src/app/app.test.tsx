// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient } from '@tanstack/react-query'
import { App, AppProviders } from './app'
import { AppRouter } from './router'

const ME = {
  username: 'admin',
  displayName: 'Admin',
  isAdmin: true,
  role: 'owner',
  can: [],
}

// The site's settings, which the shell loads before it paints.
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
  // One alarm needs someone now; one more has recovered and does not count.
  '/api/v1/alarms/counts': {
    activeAcknowledged: 0,
    activeUnacknowledged: 1,
    annunciated: 1,
    byCausality: {},
    rtn: 1,
    total: 2,
  },
}

// Signed in: the shell renders behind the AuthGuard only with a session.
// Every other API call answers 404, which the pages show as their own states.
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
            meta: { requestId: 'r', timestamp: '2026-10-06T00:00:00Z' },
            data,
          }),
      })
    })
  )
}

/**
 * Smoke test: the demo shell mounts its full provider + router stack and paints
 * the branded chrome. Rendering <App/> exercises MantineProvider (with the
 * brand theme), the data router, and the default (dashboard) route inside the
 * app shell — proving the shell boots end to end with no pack imports.
 */
describe('demo gateway-web app shell', () => {
  beforeEach(stubSignedIn)
  afterEach(() => vi.unstubAllGlobals())

  it('renders the NodeScale logo in the app shell', async () => {
    render(<App />)
    // The wordmark is the logo lockup (an image), exposed to AT via its
    // wrapper's accessible name rather than as text content. The rail and the
    // narrow-screen header each carry one; CSS shows one at a time.
    expect((await screen.findAllByLabelText('NodeScale')).length).toBeGreaterThan(0)
  })

  it('renders the core (pack-free) navigation', async () => {
    render(<App />)
    expect(
      await screen.findByRole('link', { name: /dashboard/i })
    ).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /site list/i })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /site map/i })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /firmware/i })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /settings/i })).toBeInTheDocument()
  })

  it('keeps the rail in its order', async () => {
    // What an operator sees top to bottom, whatever list builds the rail.
    render(<App />)
    const nav = await screen.findByRole('navigation', {
      name: 'Main navigation',
    })
    await screen.findByRole('link', { name: /dashboard/i })
    const rail = [...nav.querySelectorAll('a[href]')].map(
      a =>
        `${(a.querySelector('.mantine-NavLink-label')?.textContent ?? a.textContent ?? '').trim()} → ${a.getAttribute('href') ?? ''}`
    )
    expect(rail).toEqual([
      'Dashboard → /',
      'Site List → /devices',
      'Site Map → /devices/map',
      'Alarms → /alarms',
      'Firmware → /firmware',
      'Settings → /settings',
      'Users → /users',
      'Connect an Agent → /agents',
    ])
  })

  it('titles the agent page as its rail item reads', async () => {
    // The page's title and the item that opens it name one place, so they
    // read alike: "Connect an Agent" in both.
    render(<App />)
    await userEvent.click(
      await screen.findByRole('link', { name: /connect an agent/i })
    )
    expect(
      await screen.findByRole('heading', { level: 2, name: 'Connect an Agent' })
    ).toBeInTheDocument()
  })

  it.each(['viewer', 'operator'] as const)(
    'shows a %s Connect an Agent, and no Users',
    async role => {
      ANSWERS['/api/v1/auth/me'] = { ...ME, role, isAdmin: false }
      try {
        // A fresh query cache, so the shell asks who is signed in again.
        render(
          <AppProviders client={new QueryClient()}>
            <AppRouter />
          </AppProviders>
        )
        await screen.findByRole('link', { name: /dashboard/i })
        await screen.findByRole('link', { name: /settings/i })
        // Everyone connects their own assistant; only an owner manages people.
        expect(
          screen.getByRole('link', { name: /connect an agent/i })
        ).toBeInTheDocument()
        expect(screen.queryByRole('link', { name: /^users$/i })).toBeNull()
      } finally {
        ANSWERS['/api/v1/auth/me'] = ME
      }
    }
  )

  it('counts the alarms that need attention on the Alarms item', async () => {
    render(<App />)
    const alarms = await screen.findByRole('link', { name: /^Alarms/ })

    expect(await within(alarms).findByLabelText('1 alarm')).toHaveTextContent(
      '1'
    )
  })
})
