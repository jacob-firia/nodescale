// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Change password, opened from the account menu, against a stubbed gateway:
 * what it sends, each refusal, and that a form the console itself refuses
 * (too short, not matching) or a Cancel sends nothing.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { render } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient } from '@tanstack/react-query'
import { MantineProvider } from '@mantine/core'
import { MemoryRouter } from 'react-router-dom'
import { createIotTheme } from '@iot/ui/theme'

import { cleanup, screen, waitFor, within } from '../../shared/test-utils/render'
import { signInAs, signOut } from '../../shared/test-utils/sign-in-as'
import { ConsoleProviders } from '../shell/console-providers'
import { RailFoot } from '../shell/rail-foot'

const META = { requestId: 'r', timestamp: '2026-11-20T10:00:00Z' }
const ME = {
  username: 'riley.park',
  displayName: 'Riley Park',
  role: 'viewer',
  isAdmin: false,
  can: [],
}

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  })
}
function problem(
  status: number,
  title: string,
  detail: string,
  type: string
): Response {
  return new Response(JSON.stringify({ type, title, status, detail }), {
    status,
    headers: { 'content-type': 'application/problem+json' },
  })
}

type Call = { method: string; url: URL; body: unknown }

/** A gateway that knows the signed-in person; `answer` answers the password change. */
function stubGateway(
  answer: () => Response = () =>
    json(200, { meta: META, data: { otherSessionsEnded: 2 } })
) {
  const calls: Call[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string, init: RequestInit = {}) => {
      const url = new URL(input, 'http://192.168.1.20')
      const method = init.method ?? 'GET'
      calls.push({
        method,
        url,
        body: init.body ? JSON.parse(String(init.body)) : undefined,
      })
      if (url.pathname === '/api/v1/auth/me')
        return json(200, { meta: META, data: ME })
      if (url.pathname === '/api/v1/me/password' && method === 'POST')
        return answer()
      return problem(404, 'Not Found', 'none', 'about:blank')
    })
  )
  return calls
}

const changes = (calls: Call[]) => calls.filter(c => c.method !== 'GET')

async function openDialog() {
  render(
    <ConsoleProviders
      client={
        new QueryClient({ defaultOptions: { queries: { retry: false } } })
      }
      theme={createIotTheme()}
    >
      <MemoryRouter initialEntries={['/devices']}>
        {/* Mantine's test env: no transitions, and no hiding a menu whose trigger looks
            clipped. jsdom gives every element a 0×0 box, so floating-ui's check, once its
            async pass lands, hides the account menu for good; on a loaded machine it lands
            before the test clicks the item. */}
        <MantineProvider env="test">
          <RailFoot layout="rail" onToggleCollapse={() => {}} />
        </MantineProvider>
      </MemoryRouter>
    </ConsoleProviders>
  )
  await userEvent.click(
    await screen.findByRole('button', { name: /Riley Park/ })
  )
  await userEvent.click(
    await screen.findByRole('menuitem', { name: 'Change password' })
  )
  return screen.findByRole('dialog', { name: 'Change password' })
}

async function fill(
  dialog: HTMLElement,
  current: string,
  next: string,
  confirm: string
) {
  const d = within(dialog)
  if (current)
    await userEvent.type(d.getByLabelText(/^Current password/), current)
  if (next) await userEvent.type(d.getByLabelText(/^New password/), next)
  if (confirm)
    await userEvent.type(d.getByLabelText(/^Confirm new password/), confirm)
}

beforeEach(() => signInAs('viewer'))
afterEach(() => {
  cleanup()
  signOut()
  vi.unstubAllGlobals()
})

describe('Change password', () => {
  it('opens from the account menu with three empty fields and the board’s words', async () => {
    stubGateway()
    const dialog = await openDialog()
    const d = within(dialog)
    const current = d.getByLabelText(/^Current password/)
    const next = d.getByLabelText(/^New password/)
    const confirm = d.getByLabelText(/^Confirm new password/)
    expect(current).toHaveAttribute('autocomplete', 'current-password')
    expect(next).toHaveAttribute('autocomplete', 'new-password')
    expect(confirm).toHaveAttribute('autocomplete', 'new-password')
    for (const field of [current, next, confirm]) {
      expect(field).toBeRequired()
      expect(field).toHaveValue('')
    }
    expect(d.getByText('At least 8 characters')).toBeInTheDocument()
    expect(
      d.getByText(
        'Your other signed-in browsers will be signed out. Your agent key keeps working.'
      )
    ).toBeInTheDocument()
    expect(d.getByRole('button', { name: 'Cancel' })).toBeInTheDocument()
    expect(d.getByRole('button', { name: 'Close' })).toBeInTheDocument()
  })

  it('sends the current and new password, then closes and says so', async () => {
    const calls = stubGateway()
    const dialog = await openDialog()
    await fill(dialog, 'old-secret-1', 'new-secret-2', 'new-secret-2')
    await userEvent.click(
      within(dialog).getByRole('button', { name: 'Change password' })
    )
    expect(await screen.findByText('Password changed')).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(changes(calls)).toHaveLength(1)
    expect(changes(calls)[0]!.url.pathname).toBe('/api/v1/me/password')
    expect(changes(calls)[0]!.body).toEqual({
      currentPassword: 'old-secret-1',
      newPassword: 'new-secret-2',
    })
  })

  it('marks Current password when the gateway refuses it, keeping what was typed', async () => {
    stubGateway(() =>
      problem(
        400,
        'Wrong current password',
        'That is not your current password.',
        'urn:problem-type:wrong-current-password'
      )
    )
    const dialog = await openDialog()
    await fill(dialog, 'not-it-at-all', 'new-secret-2', 'new-secret-2')
    await userEvent.click(
      within(dialog).getByRole('button', { name: 'Change password' })
    )
    const d = within(dialog)
    expect(
      await d.findByText('That is not your current password.')
    ).toBeInTheDocument()
    expect(d.getByLabelText(/^Current password/)).toHaveAttribute(
      'aria-invalid',
      'true'
    )
    expect(d.getByLabelText(/^New password/)).toHaveValue('new-secret-2')
    expect(d.getByLabelText(/^Confirm new password/)).toHaveValue(
      'new-secret-2'
    )
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(screen.queryByText('Password changed')).toBeNull()
    expect(d.queryByRole('alert')).toBeNull()
  })

  it('shows any other refusal in the gateway’s words and stays open', async () => {
    stubGateway(() =>
      problem(
        403,
        'Sign in with your password',
        'Sign in with your password to change it.',
        'urn:problem-type:password-session-only'
      )
    )
    const dialog = await openDialog()
    await fill(dialog, 'old-secret-1', 'new-secret-2', 'new-secret-2')
    await userEvent.click(
      within(dialog).getByRole('button', { name: 'Change password' })
    )
    const alert = await within(dialog).findByRole('alert')
    expect(
      within(alert).getByText('Sign in with your password')
    ).toBeInTheDocument()
    expect(
      within(alert).getByText('Sign in with your password to change it.')
    ).toBeInTheDocument()
    expect(screen.queryByText('Password changed')).toBeNull()
  })

  it('refuses a new password under 8 characters itself, sending nothing', async () => {
    const calls = stubGateway()
    const dialog = await openDialog()
    await fill(dialog, 'old-secret-1', 'short', 'short')
    await userEvent.click(
      within(dialog).getByRole('button', { name: 'Change password' })
    )
    expect(within(dialog).getByLabelText(/^New password/)).toHaveAttribute(
      'aria-invalid',
      'true'
    )
    expect(
      within(dialog).getByText('Use at least 8 characters')
    ).toBeInTheDocument()
    expect(changes(calls)).toEqual([])
  })

  it('refuses a confirmation that differs itself, sending nothing', async () => {
    const calls = stubGateway()
    const dialog = await openDialog()
    await fill(dialog, 'old-secret-1', 'new-secret-2', 'new-secret-3')
    await userEvent.click(
      within(dialog).getByRole('button', { name: 'Change password' })
    )
    expect(
      within(dialog).getByLabelText(/^Confirm new password/)
    ).toHaveAttribute('aria-invalid', 'true')
    expect(within(dialog).getByText('The passwords differ')).toBeInTheDocument()
    expect(changes(calls)).toEqual([])
  })

  it.each(['Cancel', 'Close'])(
    'closes from %s, sending nothing',
    async name => {
      const calls = stubGateway()
      const dialog = await openDialog()
      await fill(dialog, 'old-secret-1', 'new-secret-2', 'new-secret-2')
      await userEvent.click(within(dialog).getByRole('button', { name }))
      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
      expect(changes(calls)).toEqual([])
    }
  )
})
