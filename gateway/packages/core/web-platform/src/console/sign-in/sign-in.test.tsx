// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Signing in, against a stubbed gateway API (jsdom): without a session the
 * console sends the visitor to /login, and signing in brings them back to the
 * page they asked for. A wrong password says so and stays put. A gateway with
 * no owner yet shows the claim form, and the claim signs its first owner in.
 */
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MantineProvider } from '@mantine/core'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'

import { RequireSession } from '../session/require-session'
import { LoginPage } from './login-page'

const BRAND = { productId: 'acme', appName: 'Acme Console', wordmark: { text: 'ACME' }, primaryColor: 'blue' }

const USER = {
  username: 'admin',
  displayName: 'Admin',
  isAdmin: true,
  role: 'owner',
  can: [],
}

function envelope(data: unknown) {
  return { meta: { requestId: 'r', timestamp: '2026-10-06T00:00:00Z' }, data }
}

/**
 * A gateway whose session starts when /auth/login is given the password, or,
 * when `setupCode` is given, a gateway with no owner whose claim with that
 * code starts one.
 */
function stubGateway(password: string, setupCode?: string): void {
  let session = false
  let claimed = setupCode === undefined
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string, init?: RequestInit) => {
      let status = 401
      let body: unknown = { title: 'Unauthorized' }
      if (url === '/api/v1/setup/status') {
        status = 200
        body = envelope({ claimed, recoveryPending: false })
      } else if (url === '/api/v1/setup/claim') {
        const sent = JSON.parse(String(init?.body)) as { code: string }
        if (!claimed && sent.code === setupCode) {
          claimed = true
          session = true
          status = 200
          body = envelope({ user: USER, recovered: false })
        }
      } else if (url === '/api/v1/auth/login') {
        const sent = JSON.parse(String(init?.body)) as { password: string }
        if (sent.password === password) {
          session = true
          status = 200
          body = envelope({ message: 'Login successful', user: {} })
        }
      } else if (url === '/api/v1/auth/me' && session) {
        status = 200
        body = envelope(USER)
      }
      return Promise.resolve({
        ok: status === 200,
        status,
        statusText: status === 200 ? 'OK' : 'Unauthorized',
        json: () => Promise.resolve(body),
      })
    })
  )
}

function renderAt(path: string): void {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  render(
    <QueryClientProvider client={client}>
      <MantineProvider>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path="/login" element={<LoginPage brand={BRAND} tagline="Acme sites" />} />
            <Route
              path="/devices"
              element={
                <RequireSession>
                  <p>Device list</p>
                </RequireSession>
              }
            />
          </Routes>
        </MemoryRouter>
      </MantineProvider>
    </QueryClientProvider>
  )
}

async function signIn(password: string): Promise<void> {
  await userEvent.type(screen.getByLabelText(/username/i), 'admin')
  await userEvent.type(screen.getByLabelText(/password/i), password)
  await userEvent.click(screen.getByRole('button', { name: /sign in/i }))
}

describe('signing in', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('sends a visitor without a session to /login, then back after signing in', async () => {
    stubGateway('a-password')
    renderAt('/devices')

    expect(
      await screen.findByRole('button', { name: /sign in/i })
    ).toBeInTheDocument()
    expect(screen.queryByText('Device list')).not.toBeInTheDocument()

    await signIn('a-password')
    expect(await screen.findByText('Device list')).toBeInTheDocument()
  })

  it('says so when the password is wrong, and stays on /login', async () => {
    stubGateway('a-password')
    renderAt('/devices')
    await screen.findByRole('button', { name: /sign in/i })

    await signIn('nope')
    expect(
      await screen.findByText('Wrong username or password.')
    ).toBeInTheDocument()
    expect(screen.queryByText('Device list')).not.toBeInTheDocument()
  })

  it('shows the claim form on a gateway with no owner, and the claim signs in', async () => {
    stubGateway('a-password', 'ABCDEFGHJKMN')
    renderAt('/devices')

    const code = await screen.findByLabelText(/setup code/i)
    expect(
      screen.queryByRole('button', { name: /^sign in$/i })
    ).not.toBeInTheDocument()
    await userEvent.type(code, 'abcd-efgh-jkmn')
    await userEvent.type(screen.getByLabelText(/owner username/i), 'admin')
    await userEvent.type(screen.getByLabelText(/^password/i), 'a-long-password')
    await userEvent.type(screen.getByLabelText(/confirm password/i), 'a-long-password')
    await userEvent.click(screen.getByRole('button', { name: /claim and sign in/i }))

    expect(await screen.findByText('Device list')).toBeInTheDocument()
  })
})
