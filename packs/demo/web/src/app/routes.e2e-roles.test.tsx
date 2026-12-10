// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Every screen of the console, as each role, against a real gateway-server
 * with login on and one user per role (the `e2e-roles` project).
 *
 * On every route, for every role, the page loads without asking the gateway
 * for anything the role would be refused (no 403), and without falling into
 * the error page or back to sign-in. As a viewer or an operator, every button
 * the page leaves enabled is then pressed, and the gateway must refuse none of
 * what follows: a control above the role is either absent or disabled, on any
 * page, with no test written for it. Where a role may not change what a page
 * shows, the page says which role can, and offers no control that would fail:
 * a viewer edits no property, only the owner adds firmware, changes the site
 * settings or opens the node's command line.
 */
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient } from '@tanstack/react-query'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { useAuthStore } from '@iot/web-platform/app/stores'
import { ROLE_USERS } from '@iot/web-platform/shared/test-utils/e2e/role-users'
import type { Role } from '@iot/web-platform/shared/api/generated/types.gen'

import { AppProviders } from './app'
import { appRoutes } from './router'

const NODE = 'node-tst_node-1'

const PATHS = [
  '/',
  '/devices',
  '/devices/map',
  `/devices/${NODE}`,
  `/devices/${NODE}/properties`,
  `/devices/${NODE}/terminal`,
  '/alarms',
  '/firmware',
  '/firmware/library',
  '/firmware/update',
  '/firmware/config',
  '/settings',
  '/settings/mesh',
  '/settings/networking',
  '/agents',
] as const

const ROLES: readonly Role[] = ['viewer', 'operator', 'owner']

function gateway(path: string): string {
  return `${(globalThis as { __GATEWAY_URL__?: string }).__GATEWAY_URL__}${path}`
}

/** Every request the page made, with its answer's status. */
let seen: { url: string; method: string; status: number }[] = []
/**
 * The current test's requests still waiting on an answer. Each test gets a
 * counter of its own, and a request counts against the one current when it
 * started: a request the last test's page left in flight is answered after
 * the next test has begun, and would otherwise take the new test's count
 * below zero. settle() then either never sees 0 and times out, or sees 0
 * while one of the new test's own requests is still open.
 */
let inFlight = { count: 0 }
const realFetch = globalThis.fetch

beforeEach(() => {
  seen = []
  inFlight = { count: 0 }
  globalThis.fetch = async (input, init) => {
    const counter = inFlight
    counter.count++
    try {
      const response = await realFetch(input, init)
      const url = input instanceof Request ? input.url : String(input)
      const method =
        init?.method ?? (input instanceof Request ? input.method : 'GET')
      seen.push({ url, method, status: response.status })
      return response
    } finally {
      counter.count--
    }
  }
})

afterEach(() => {
  cleanup()
  globalThis.fetch = realFetch
  useAuthStore.getState().clearUser()
})

async function signInAs(role: Role): Promise<void> {
  const r = await realFetch(gateway('/api/v1/auth/login'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(ROLE_USERS[role]),
  })
  expect(r.status).toBe(200)
}

async function settle(): Promise<void> {
  await new Promise(r => setTimeout(r, 750))
  await waitFor(() => expect(inFlight.count).toBe(0), { timeout: 10000 })
}

/** Signing out would end the walk's session, so it is the one button left alone. */
const LEAVE_ALONE = /sign out|log ?out/i

/** Presses every button the page shows enabled, once each. */
async function pressEveryEnabledButton(): Promise<number> {
  const enabled = screen
    .queryAllByRole('button')
    .filter(
      b =>
        !b.matches(':disabled') &&
        !LEAVE_ALONE.test(b.textContent ?? '') &&
        !LEAVE_ALONE.test(b.getAttribute('aria-label') ?? '')
    )
  let pressed = 0
  for (const button of enabled) {
    // A press can re-render the page or move to another; a button that left
    // the page, or was disabled meanwhile, is not pressed.
    if (!button.isConnected || button.matches(':disabled')) continue
    fireEvent.click(button)
    pressed++
    await new Promise(r => setTimeout(r, 50))
  }
  await settle()
  return pressed
}

/** Renders the console at `path` and waits for its requests to settle. */
async function visit(path: string): Promise<void> {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  const router = createMemoryRouter(appRoutes, { initialEntries: [path] })
  render(
    <AppProviders client={client}>
      <RouterProvider router={router} />
    </AppProviders>
  )
  // The shell asks who is signed in first; the page's own reads follow.
  await waitFor(() =>
    expect(seen.some(s => s.url.endsWith('/auth/me'))).toBe(true)
  )
  await settle()
}

describe.each(ROLES)('the console, signed in as the %s', role => {
  beforeEach(async () => {
    await signInAs(role)
  })

  it.each(PATHS)(`loads %s with nothing the ${role} is refused`, async path => {
    await visit(path)
    expect(screen.queryByText('Something went wrong')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Sign in' })).toBeNull()
    expect(seen.filter(s => s.status === 403)).toEqual([])
    if (role !== 'owner') {
      await pressEveryEnabledButton()
      expect(seen.filter(s => s.status === 403)).toEqual([])
    }
  })

  it('offers the node command line to an operator or the owner', async () => {
    await visit(`/devices/${NODE}/terminal`)
    // A viewer gets the console's one restriction notice, and no command line
    // behind it.
    const notice = screen.queryByRole('alert', { name: 'Operators only' })
    expect(notice !== null).toBe(role === 'viewer')
    if (notice !== null) {
      expect(
        within(notice).getByText(
          'The device terminal sends commands straight to a node.'
        )
      ).toBeInTheDocument()
    }
    expect(screen.queryByRole('textbox', { name: 'Command' }) !== null).toBe(
      role !== 'viewer'
    )
  })

  it('offers firmware upload to an operator or the owner', async () => {
    await visit('/firmware/library')
    expect(screen.queryByTestId('restriction-notice') !== null).toBe(
      role === 'viewer'
    )
    expect(
      screen.queryByRole('button', { name: 'Choose files' }) !== null
    ).toBe(role !== 'viewer')
  })

  it('lets an operator or the owner change the site settings', async () => {
    await visit('/settings')
    const save = await screen.findByRole('button', { name: 'Save location' })
    if (role !== 'viewer') expect(save).toBeEnabled()
    else expect(save).toBeDisabled()
  })

  it('lets an operator or the owner edit a property, never a viewer', async () => {
    await visit(`/devices/${NODE}/properties`)
    // The status line shows once the node's properties have loaded.
    await screen.findByText(/Last updated/, undefined, { timeout: 15000 })
    const edits = screen.queryAllByRole('button', { name: /^Edit / })
    const reason = screen.queryByText(
      /^Your role can't change these; they need the operator\srole\.$/
    )
    if (role === 'viewer') {
      // A viewer gets no pencil at all, and one line saying why.
      expect(edits).toEqual([])
      expect(reason).toBeInTheDocument()
    } else {
      expect(edits.filter(b => !b.matches(':disabled')).length).toBeGreaterThan(
        0
      )
      expect(reason).toBeNull()
    }
  })

  it('gives every role a key of its own, never above the role', async () => {
    /** Turns off the role's key, if it has a working one, through the API. */
    const turnOffMine = async (): Promise<void> => {
      const r = await realFetch(gateway('/api/v1/me/agent-key'))
      const key = ((await r.json()) as { data: { jti: string; state: string } | null }).data
      if (key?.state === 'active') {
        const off = await realFetch(
          gateway(`/api/v1/me/agent-key?jti=${encodeURIComponent(key.jti)}`),
          { method: 'DELETE' }
        )
        expect(off.status).toBe(200)
      }
    }
    // The walk above presses Create my key for a viewer and an operator, so
    // the role may hold a key already.
    await turnOffMine()
    await visit('/agents')
    const user = userEvent.setup()

    // The cap: Look only by default; Operator never for a viewer.
    const operator = await screen.findByRole('radio', {
      name: 'Look and make changes (Operator)',
    })
    expect(screen.getByRole('radio', { name: 'Look only (Viewer)' })).toBeChecked()
    if (role === 'viewer') expect(operator).toBeDisabled()
    else expect(operator).toBeEnabled()

    // Create: the line is shown once, and Copy puts it on the clipboard.
    await user.click(screen.getByRole('button', { name: 'Create my key' }))
    await screen.findByText('Copy this line now', undefined, { timeout: 10000 })
    await user.click(screen.getByRole('button', { name: 'Copy the line' }))
    const line = await navigator.clipboard.readText()
    const key = /Authorization: Bearer ([A-Za-z0-9_.-]+)"/.exec(line)?.[1]
    expect(key).toBeDefined()
    expect(line).toContain('claude mcp add --transport http -s user ')
    const exchange = (): Promise<Response> =>
      realFetch(gateway('/api/v1/auth/agent-session'), {
        method: 'POST',
        headers: { Authorization: `Bearer ${key}` },
      })
    // The copied key is one the gateway accepts. Its session replaces the
    // person's in the cookie jar, so they sign in again.
    expect((await exchange()).status).toBe(200)
    await signInAs(role)

    // Done forgets it: the card shows the key's facts, never the key.
    await user.click(screen.getByRole('button', { name: 'Done' }))
    expect(await screen.findByText('Active', undefined, { timeout: 10000 })).toBeInTheDocument()
    expect(document.body.textContent).not.toContain(key)

    // Turned off, it stops working.
    await turnOffMine()
    expect((await exchange()).status).toBe(401)
    expect(seen.filter(s => s.status === 403)).toEqual([])
  })
})
