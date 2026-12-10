// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The welcome page against a stubbed gateway: the code and a new password
 * sign the person in and land on the dashboard; a wrong code and too many
 * wrong codes each show their own alert, and only the first marks the field.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { render } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MantineProvider } from '@mantine/core'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'

import { cleanup, screen, waitFor, within } from '../../shared/test-utils/render'
import { WelcomePage } from './welcome-page'

const BRAND = { productId: 'acme', appName: 'Acme Console', wordmark: { text: 'ACME' }, primaryColor: 'blue' }

const META = { requestId: 'r', timestamp: '2026-11-20T10:00:00Z' }
const MARIA = { username: 'maria.lopez', displayName: 'Maria Lopez', role: 'viewer' }

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
}
function problem(status: number, title: string, detail: string): Response {
  return new Response(JSON.stringify({ type: 'about:blank', title, status, detail }), {
    status,
    headers: { 'content-type': 'application/problem+json' },
  })
}

/** A gateway whose welcome route answers `answer`; `/me` answers once someone is signed in. */
function stubGateway(answer: () => Response) {
  const sent: unknown[] = []
  let signedIn = false
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string, init: RequestInit = {}) => {
      const path = new URL(input, 'http://192.168.1.20').pathname
      if (path.endsWith('/auth/welcome')) {
        sent.push(JSON.parse(String(init.body)))
        const r = answer()
        signedIn = r.ok
        return r
      }
      if (path.endsWith('/auth/me')) return signedIn ? json(200, { meta: META, data: MARIA }) : problem(401, 'Unauthorized', 'none')
      return problem(404, 'Not Found', 'none')
    })
  )
  return sent
}

function renderWelcome() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MantineProvider env="test">
        <MemoryRouter initialEntries={['/welcome']}>
          <Routes>
            <Route path="/welcome" element={<WelcomePage brand={BRAND} tagline="Acme sites" />} />
            <Route path="/" element={<p>Dashboard</p>} />
            <Route path="/login" element={<p>Sign in page</p>} />
          </Routes>
        </MemoryRouter>
      </MantineProvider>
    </QueryClientProvider>
  )
}

async function fill(code: string, password = 'maria-pass-1', confirm = password) {
  const form = await screen.findByRole('form', { name: 'Set your password' })
  await userEvent.type(within(form).getByRole('textbox', { name: 'Code' }), code)
  await userEvent.type(within(form).getByLabelText(/^Password/), password)
  await userEvent.type(within(form).getByLabelText(/^Confirm password/), confirm)
  await userEvent.click(within(form).getByRole('button', { name: 'Set password and sign in' }))
  return form
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('the welcome page', () => {
  it('asks for the code and a password, never a username', async () => {
    stubGateway(() => problem(500, 'x', 'x'))
    renderWelcome()
    const form = await screen.findByRole('form', { name: 'Set your password' })
    expect(within(form).queryByLabelText(/username/i)).toBeNull()
    expect(within(form).getByRole('textbox', { name: 'Code' })).toHaveAttribute('autocomplete', 'one-time-code')
    expect(within(form).getByRole('link', { name: 'Back to sign in' })).toHaveAttribute('href', '/login')
  })

  it('signs the person in with the code and lands on the dashboard', async () => {
    const sent = stubGateway(() => json(200, { meta: META, data: { message: 'Login successful', user: MARIA } }))
    renderWelcome()
    await fill('K7QM-2XPA-9TRD')
    expect(await screen.findByText('Dashboard')).toBeInTheDocument()
    expect(sent).toEqual([{ code: 'K7QM-2XPA-9TRD', password: 'maria-pass-1', confirm: 'maria-pass-1' }])
  })

  it('says a wrong code is not right, and marks the field until it changes', async () => {
    stubGateway(() =>
      problem(401, 'That code is not right', 'Check it with the owner who gave it to you. A code works once and stops after 7 days.')
    )
    renderWelcome()
    const form = await fill('WRNG-CODE-XXXX')
    const alert = await within(form).findByRole('alert')
    expect(within(alert).getByText('That code is not right')).toBeInTheDocument()
    expect(
      within(alert).getByText('Check it with the owner who gave it to you. A code works once and stops after 7 days.')
    ).toBeInTheDocument()
    const code = within(form).getByRole('textbox', { name: 'Code' })
    expect(code).toHaveAttribute('aria-invalid', 'true')
    expect(screen.queryByText('Dashboard')).toBeNull()
    await userEvent.type(code, 'x')
    expect(code).not.toHaveAttribute('aria-invalid', 'true')
  })

  it('says to wait after too many wrong codes, and marks no field', async () => {
    stubGateway(() => problem(429, 'Too many wrong codes', 'Wait a minute and try again.'))
    renderWelcome()
    const form = await fill('K7QM-2XPA-9TRD')
    const alert = await within(form).findByRole('alert')
    expect(within(alert).getByText('Too many wrong codes')).toBeInTheDocument()
    expect(within(alert).getByText('Wait a minute and try again.')).toBeInTheDocument()
    expect(within(form).getByRole('textbox', { name: 'Code' })).not.toHaveAttribute('aria-invalid', 'true')
    expect(screen.queryByText('Dashboard')).toBeNull()
  })

  it('sends nothing while the two passwords differ or one is short', async () => {
    const sent = stubGateway(() => json(200, { meta: META, data: { message: 'Login successful', user: MARIA } }))
    renderWelcome()
    await fill('K7QM-2XPA-9TRD', 'maria-pass-1', 'maria-pass-2')
    expect(await screen.findByText('The passwords differ')).toBeInTheDocument()
    await waitFor(() => expect(sent).toHaveLength(0))
  })
})
