// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The sign-in page against a real gateway-server with login on and no user
 * (the `e2e-auth` project): it shows the claim form, a setup code from
 * gw-setup-code creates the owner and signs them in, and the code then fails.
 */
import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { MantineProvider } from '@mantine/core'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { readSetupCode } from '@iot/web-platform/shared/test-utils/e2e'

import { LoginPage, RequireSession } from '@iot/web-platform/console'

import { demoConsole } from './console'

const OWNER = { username: 'first-owner', password: 'owner-password-1' }

function renderAt(path: string): void {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  render(
    <QueryClientProvider client={client}>
      <MantineProvider>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path="/login" element={<LoginPage brand={demoConsole.brand} tagline={demoConsole.tagline} />} />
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

function gateway(path: string): string {
  return `${(globalThis as { __GATEWAY_URL__?: string }).__GATEWAY_URL__}${path}`
}

describe('a new gateway', () => {
  it('shows the claim form, and a setup code signs the first owner in once', async () => {
    renderAt('/devices')

    const code = await screen.findByLabelText(/setup code/i)
    fireEvent.change(code, {
      target: { value: readSetupCode('.e2e-auth-server-port') },
    })
    fireEvent.change(screen.getByLabelText(/owner username/i), {
      target: { value: OWNER.username },
    })
    fireEvent.change(screen.getByLabelText(/^password/i), {
      target: { value: OWNER.password },
    })
    fireEvent.change(screen.getByLabelText(/confirm password/i), {
      target: { value: OWNER.password },
    })
    fireEvent.click(screen.getByRole('button', { name: /claim and sign in/i }))

    expect(
      await screen.findByText('Device list', {}, { timeout: 10000 })
    ).toBeInTheDocument()

    const me = await fetch(gateway('/api/v1/auth/me'))
    expect(me.status).toBe(200)
    expect(((await me.json()) as { data: { role: string } }).data.role).toBe(
      'owner'
    )

    const again = await fetch(gateway('/api/v1/setup/claim'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        code: readSetupCode('.e2e-auth-server-port'),
        username: 'second-owner',
        password: 'second-password',
      }),
    })
    expect(again.status).toBe(409)
  })
})
