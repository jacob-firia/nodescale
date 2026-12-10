// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The console's route table, against a stubbed gateway. Signed out: the
 * sign-in page carries the app's brand, "I have a code" opens the welcome
 * page, the welcome page and an app's public page open signed out, and a
 * signed-in page sends the visitor to sign in. Signed in: the app's pages,
 * the Users page and a pack's pages open inside the shell, and an unknown
 * address is the not-found page.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

import { renderConsole } from './test-console'

const META = { requestId: 'r', timestamp: '2026-11-20T10:00:00Z' }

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

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  })
}

function problem(status: number, title: string): Response {
  return new Response(
    JSON.stringify({ type: 'about:blank', title, status, detail: title }),
    { status, headers: { 'content-type': 'application/problem+json' } }
  )
}

/**
 * A claimed gateway. Signed out, setup status answers and everything else
 * 401; signed in, it knows the person and the site's settings, and anything
 * else is not found.
 */
function stubGateway({ signedIn }: { readonly signedIn: boolean }): void {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string) => {
      const path = new URL(input, 'http://192.168.1.20').pathname
      if (path === '/api/v1/setup/status')
        return json(200, { meta: META, data: { claimed: true, recoveryPending: false } })
      if (!signedIn) return problem(401, 'Unauthorized')
      if (path === '/api/v1/auth/me') return json(200, { meta: META, data: ME })
      if (path === '/api/v1/gateway/settings')
        return json(200, { meta: META, data: SETTINGS })
      return problem(404, 'Not Found')
    })
  )
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('signed out', () => {
  it("shows the sign-in page in the app's brand", async () => {
    stubGateway({ signedIn: false })
    renderConsole('/login')
    await screen.findByRole('button', { name: 'Sign in' })
    expect(screen.getByLabelText('ACME')).toBeInTheDocument()
    expect(screen.getByText('Acme sites')).toBeInTheDocument()
  })

  it('offers "I have a code", which opens the welcome page', async () => {
    stubGateway({ signedIn: false })
    const router = renderConsole('/login')
    await screen.findByRole('button', { name: 'Sign in' })
    await userEvent.click(screen.getByRole('link', { name: 'I have a code' }))
    expect(await screen.findByRole('form', { name: 'Set your password' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/welcome')
  })

  it('leaves the welcome page open to someone signed out', async () => {
    stubGateway({ signedIn: false })
    const router = renderConsole('/welcome')
    expect(await screen.findByRole('form', { name: 'Set your password' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/welcome')
  })

  it("leaves an app's public page open to someone signed out", async () => {
    stubGateway({ signedIn: false })
    const router = renderConsole('/about', {
      publicRoutes: [{ path: '/about', element: <p>About this console</p> }],
    })
    expect(await screen.findByText('About this console')).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/about')
  })

  it('sends a visitor to sign in from a signed-in page', async () => {
    stubGateway({ signedIn: false })
    const router = renderConsole('/things')
    await screen.findByRole('button', { name: 'Sign in' })
    expect(router.state.location.pathname).toBe('/login')
  })
})

describe('signed in', () => {
  it("opens the app's page inside the shell", async () => {
    stubGateway({ signedIn: true })
    renderConsole('/things')
    expect(
      await screen.findByRole('heading', { level: 2, name: 'Things' })
    ).toBeInTheDocument()
    expect(
      screen.getByRole('navigation', { name: 'Main navigation' })
    ).toBeInTheDocument()
  })

  it("opens a pack's page inside the shell", async () => {
    stubGateway({ signedIn: true })
    renderConsole('/acme', {
      moduleRoutes: [{ path: '/acme', element: <p>Acme page body</p> }],
    })
    expect(await screen.findByText('Acme page body')).toBeInTheDocument()
    expect(
      screen.getByRole('navigation', { name: 'Main navigation' })
    ).toBeInTheDocument()
  })

  it('opens the Users page inside the shell', async () => {
    stubGateway({ signedIn: true })
    renderConsole('/users')
    expect(
      await screen.findByRole('heading', { level: 2, name: 'Users' })
    ).toBeInTheDocument()
    expect(
      screen.getByRole('navigation', { name: 'Main navigation' })
    ).toBeInTheDocument()
  })

  it('shows the not-found page for an unknown address', async () => {
    stubGateway({ signedIn: true })
    renderConsole('/no-such-page')
    const heading = await screen.findByRole('heading', { name: 'Page not found' })
    expect(heading).toBeInTheDocument()
    const nav = screen.getByRole('navigation', { name: 'Main navigation' })
    expect(within(nav).getByRole('link', { name: 'Home' })).toBeInTheDocument()
  })
})
