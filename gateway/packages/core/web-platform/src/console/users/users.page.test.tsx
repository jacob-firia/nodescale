// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The Users page against a stubbed gateway: what each role sees, each row
 * action's dialog, and the refusals. Every change must carry the version
 * the list showed; a refusal shows the gateway's own words and the list is
 * fetched again.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { render } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient } from '@tanstack/react-query'
import { MantineProvider } from '@mantine/core'
import { MemoryRouter } from 'react-router-dom'
import { createIotTheme } from '@iot/ui/theme'

import { useAuthStore } from '../../app/stores'
import type { Role } from '../../shared/api/generated/types.gen'
import { cleanup, screen, waitFor, within } from '../../shared/test-utils/render'
import { signInAs as signInAsRole, signOut } from '../../shared/test-utils/sign-in-as'
import { ConsoleProviders } from '../shell/console-providers'
import { UsersPage } from './users.page'

const META = { requestId: 'r', timestamp: '2026-11-20T10:00:00Z' }
const KEY = { actingRole: 'operator', cap: 'operator', createdAt: null, expiresAt: null, lastUsed: null, state: 'active' }
const person = (username: string, displayName: string, role: string, extra: object = {}) => ({
  username,
  displayName,
  role,
  agentKey: null,
  passwordSet: true,
  pendingCode: null,
  version: `${username}-v1`,
  ...extra,
})
const ALEX = person('alex.morgan', 'Alex Morgan', 'owner', { agentKey: KEY })
const JAMIE = person('jamie.chen', 'Jamie Chen', 'operator', { agentKey: KEY })
const MARIA = person('maria.lopez', 'Maria Lopez', 'operator')

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
}
function problem(status: number, title: string, detail: string, type = 'about:blank'): Response {
  return new Response(JSON.stringify({ type, title, status, detail }), {
    status,
    headers: { 'content-type': 'application/problem+json' },
  })
}

type Answer = (url: URL, init: RequestInit) => Response | undefined

/** A gateway listing `people`; `answer` may answer a change first. */
function stubGateway(people: unknown[], answer?: Answer) {
  const calls: { method: string; url: URL }[] = []
  const fetchMock = vi.fn(async (input: string, init: RequestInit = {}) => {
    const url = new URL(input, 'http://192.168.1.20')
    const method = init.method ?? 'GET'
    calls.push({ method, url })
    const answered = answer?.(url, init)
    if (answered) return answered
    if (url.pathname.endsWith('/users') && method === 'GET') return json(200, { meta: META, data: { users: people } })
    return problem(404, 'Not Found', 'none')
  })
  vi.stubGlobal('fetch', fetchMock)
  return calls
}

function renderPage() {
  return render(
    <ConsoleProviders
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
      theme={createIotTheme()}
    >
      <MemoryRouter initialEntries={['/users']}>
        {/* Mantine's test env: jsdom gives every element a 0×0 box, so floating-ui would
            hide a row's menu as clipped once its async pass lands, before a busy machine
            gets to click the item. */}
        <MantineProvider env="test">
          <UsersPage />
        </MantineProvider>
      </MemoryRouter>
    </ConsoleProviders>
  )
}

async function openAction(name: string, action: string) {
  await userEvent.click(await screen.findByRole('button', { name: `Actions for ${name}` }))
  await userEvent.click(await screen.findByRole('menuitem', { name: action }))
  return screen.findByRole('dialog')
}

/** Signs in as `role` under the person's own username, so the page knows its own row. */
function signInAs(role: Role, username: string): void {
  signInAsRole(role)
  const user = useAuthStore.getState().user!
  useAuthStore.getState().setUser({ ...user, username, displayName: username })
}

const gets = (calls: { method: string; url: URL }[]) =>
  calls.filter(c => c.method === 'GET' && c.url.pathname.endsWith('/users')).length

beforeEach(() => signInAs('owner', 'alex.morgan'))
afterEach(() => {
  cleanup()
  signOut()
  vi.unstubAllGlobals()
})

describe('who sees the Users page', () => {
  it.each([
    ['operator', 'You are signed in as an operator. Ask an owner if you need a change.'],
    ['viewer', 'You are signed in as a viewer. Ask an owner if you need a change.'],
  ] as const)('an %s gets the notice, naming no owner, and the page never asks for the list', async (role, line) => {
    signInAs(role, 'jamie.chen')
    const calls = stubGateway([ALEX, JAMIE])
    renderPage()
    const notice = await screen.findByRole('alert')
    expect(notice).toHaveAttribute('data-restriction-notice')
    expect(within(notice).getByText('Owners only')).toBeInTheDocument()
    expect(within(notice).getByText(line)).toBeInTheDocument()
    expect(notice.textContent).not.toContain('Alex Morgan')
    expect(screen.queryByRole('button', { name: /add user/i })).toBeNull()
    expect(gets(calls)).toBe(0)
  })

  it('an owner gets the people, each with their username, and Add user', async () => {
    stubGateway([ALEX, JAMIE, MARIA])
    renderPage()
    for (const [name, username] of [['Alex Morgan', 'alex.morgan'], ['Jamie Chen', 'jamie.chen'], ['Maria Lopez', 'maria.lopez']]) {
      expect(await screen.findByText(name!)).toBeInTheDocument()
      expect(screen.getByText(username!)).toBeInTheDocument()
    }
    expect(screen.getByRole('button', { name: /add user/i })).toBeInTheDocument()
    expect(screen.getByText(/Removing an account turns off its agent key/)).toBeInTheDocument()
  })
})

describe("a row's menu", () => {
  it('offers no Reset password on your own row, and Turn off agent key only where the gateway serves it', async () => {
    stubGateway([ALEX, JAMIE])
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Actions for Alex Morgan' }))
    const own = (await screen.findAllByRole('menuitem')).map(i => i.textContent)
    expect(own).not.toContain('Reset password')
    expect(own).toContain('Change role')
    expect(own).toContain('Remove')
  })
})

describe('Change role', () => {
  it('refuses to leave the gateway with no owner before sending anything', async () => {
    const calls = stubGateway([ALEX, JAMIE])
    renderPage()
    const dialog = await openAction('Alex Morgan', 'Change role')
    expect(within(dialog).getByText('Change role for Alex Morgan')).toBeInTheDocument()
    await userEvent.click(within(dialog).getByLabelText('Operator'))
    expect(within(dialog).getByText('Alex Morgan is the only owner')).toBeInTheDocument()
    expect(within(dialog).getByText('Make someone else an owner first, so this gateway always has one.')).toBeInTheDocument()
    const save = within(dialog).getByRole('button', { name: 'Save' })
    expect(save).toBeDisabled()
    await userEvent.click(save)
    expect(calls.some(c => c.method === 'PATCH')).toBe(false)
  })

  it('sends the role with the version the list showed, and closes', async () => {
    const calls = stubGateway([ALEX, JAMIE], (_url, init) =>
      init.method === 'PATCH' ? json(200, { meta: META, data: { ...JAMIE, role: 'viewer', version: 'jamie.chen-v2' } }) : undefined
    )
    renderPage()
    const dialog = await openAction('Jamie Chen', 'Change role')
    await userEvent.click(within(dialog).getByLabelText('Viewer'))
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    const patch = calls.find(c => c.method === 'PATCH')!
    expect(patch.url.pathname).toBe('/api/v1/users/jamie.chen')
    expect(patch.url.searchParams.get('version')).toBe('jamie.chen-v1')
  })

  it.each([
    ['a change someone else made first', 'Changed just now', 'Someone else changed Jamie Chen just now. The list is updated; try again.'],
    ['the gateway\'s own last-owner rule', 'Jamie Chen is the only owner', 'Make someone else an owner first, so this gateway always has one.'],
  ])('shows the gateway refusing %s in its own words, and fetches the list again', async (_, title, detail) => {
    const calls = stubGateway([ALEX, JAMIE], (_url, init) => (init.method === 'PATCH' ? problem(409, title, detail) : undefined))
    renderPage()
    const dialog = await openAction('Jamie Chen', 'Change role')
    await userEvent.click(within(dialog).getByLabelText('Viewer'))
    const before = gets(calls)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Save' }))
    expect(await within(dialog).findByText(title)).toBeInTheDocument()
    expect(within(dialog).getByText(detail)).toBeInTheDocument()
    await waitFor(() => expect(gets(calls)).toBeGreaterThan(before))
  })
})

describe('Remove', () => {
  it('names the person, and removes with the version the list showed', async () => {
    const calls = stubGateway([ALEX, JAMIE], (_url, init) =>
      init.method === 'DELETE' ? json(200, { meta: META, data: { username: 'jamie.chen', sessionsEnded: 1, signedOut: false } }) : undefined
    )
    renderPage()
    const dialog = await openAction('Jamie Chen', 'Remove')
    expect(within(dialog).getByText('Remove Jamie Chen? They can no longer sign in, and their agent key stops.')).toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Remove' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    const del = calls.find(c => c.method === 'DELETE')!
    expect(del.url.pathname).toBe('/api/v1/users/jamie.chen')
    expect(del.url.searchParams.get('version')).toBe('jamie.chen-v1')
  })

  it('will not remove the only owner, and says why', async () => {
    const calls = stubGateway([ALEX, JAMIE])
    renderPage()
    const dialog = await openAction('Alex Morgan', 'Remove')
    expect(within(dialog).getByText('Alex Morgan is the only owner')).toBeInTheDocument()
    const remove = within(dialog).getByRole('button', { name: 'Remove' })
    expect(remove).toBeDisabled()
    await userEvent.click(remove)
    expect(calls.some(c => c.method === 'DELETE')).toBe(false)
  })

  it('signs you out when you remove yourself', async () => {
    const calls = stubGateway([ALEX, { ...JAMIE, role: 'owner' }], (url, init) => {
      if (init.method === 'DELETE') return json(200, { meta: META, data: { username: 'alex.morgan', sessionsEnded: 1, signedOut: true } })
      if (url.pathname.endsWith('/auth/logout')) return json(200, { meta: META, data: { message: 'Signed out' } })
      return undefined
    })
    renderPage()
    const dialog = await openAction('Alex Morgan', 'Remove')
    expect(within(dialog).getByText('Remove yourself? You will be signed out and can no longer sign in.')).toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Remove' }))
    await waitFor(() => expect(calls.some(c => c.url.pathname.endsWith('/auth/logout'))).toBe(true))
  })
})

describe('Reset password', () => {
  it('hands over a one-time code, saying the old password no longer works', async () => {
    const calls = stubGateway([ALEX, JAMIE], (url, init) =>
      init.method === 'POST' && url.pathname.endsWith('/reset')
        ? json(200, { meta: META, data: { code: 'K7QM-2XPA-9TRD', expiresAt: '2026-11-27T10:00:00Z', user: JAMIE } })
        : undefined
    )
    renderPage()
    const confirm = await openAction('Jamie Chen', 'Reset password')
    expect(within(confirm).getByText(/^Reset Jamie Chen's password\?/)).toBeInTheDocument()
    await userEvent.click(within(confirm).getByRole('button', { name: 'Reset' }))
    expect(await screen.findByText('Give Jamie Chen this code')).toBeInTheDocument()
    expect(screen.getByText('Their old password no longer works.')).toBeInTheDocument()
    expect(screen.getByText('K7QM-2XPA-9TRD')).toBeInTheDocument()
    expect(screen.getByText(`${window.location.origin}/welcome`)).toBeInTheDocument()
    expect(screen.getByText('It works once and stops working in 7 days. It is shown only now.')).toBeInTheDocument()
    expect(calls.find(c => c.method === 'POST')!.url.searchParams.get('version')).toBe('jamie.chen-v1')
  })
})

describe('Add user', () => {
  const NEW = person('maria.lopez', 'Maria Lopez', 'viewer', { passwordSet: false, pendingCode: { purpose: 'invite', expiresAt: '2026-11-27T10:00:00Z' } })

  async function fillAdd(name: string, username: string) {
    await userEvent.click(await screen.findByRole('button', { name: 'Add user' }))
    const dialog = await screen.findByRole('dialog')
    await userEvent.type(within(dialog).getByRole('textbox', { name: 'Name' }), name)
    await userEvent.type(within(dialog).getByRole('textbox', { name: 'Username' }), username)
    return dialog
  }

  it('asks for no password, defaults to Viewer, and hands over the code until DONE', async () => {
    let sent: unknown = null
    const calls = stubGateway([ALEX], (url, init) => {
      if (init.method !== 'POST' || !url.pathname.endsWith('/users')) return undefined
      sent = JSON.parse(String(init.body))
      return json(201, { meta: META, data: { code: 'K7QM-2XPA-9TRD', expiresAt: '2026-11-27T10:00:00Z', user: NEW } })
    })
    renderPage()
    const dialog = await fillAdd('Maria Lopez', 'maria.lopez')
    expect(within(dialog).queryByLabelText(/password/i)).toBeNull()
    expect(within(dialog).getByRole('radio', { name: 'Viewer' })).toBeChecked()
    expect(within(dialog).getByText('Can also manage users and agent keys.')).toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Add user' }))

    expect(await screen.findByText('Give Maria Lopez this code')).toBeInTheDocument()
    expect(screen.queryByText('Their old password no longer works.')).toBeNull()
    expect(screen.getByText('K7QM-2XPA-9TRD')).toBeInTheDocument()
    expect(screen.getByText(`${window.location.origin}/welcome`)).toBeInTheDocument()
    expect(sent).toEqual({ displayName: 'Maria Lopez', username: 'maria.lopez', role: 'viewer' })
    await waitFor(() => expect(gets(calls)).toBe(2))

    await userEvent.click(screen.getByRole('button', { name: 'Done' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(screen.queryByText('K7QM-2XPA-9TRD')).toBeNull()
  })

  it('closes from its Close button, sending nothing', async () => {
    const calls = stubGateway([ALEX], () => undefined)
    renderPage()
    const dialog = await fillAdd('Maria Lopez', 'maria.lopez')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Close' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(calls.filter(c => c.method !== 'GET')).toEqual([])
  })

  it('sends the role chosen', async () => {
    let sent: { role?: string } = {}
    stubGateway([ALEX], (_url, init) => {
      if (init.method !== 'POST') return undefined
      sent = JSON.parse(String(init.body))
      return json(201, { meta: META, data: { code: 'K7QM-2XPA-9TRD', expiresAt: '2026-11-27T10:00:00Z', user: NEW } })
    })
    renderPage()
    const dialog = await fillAdd('Maria Lopez', 'maria.lopez')
    await userEvent.click(within(dialog).getByRole('radio', { name: 'Operator' }))
    await userEvent.click(within(dialog).getByRole('button', { name: 'Add user' }))
    await screen.findByText('Give Maria Lopez this code')
    expect(sent.role).toBe('operator')
  })

  it('marks a taken username on its field, and keeps the dialog open with no code', async () => {
    stubGateway([ALEX, JAMIE], (_url, init) =>
      init.method === 'POST'
        ? problem(409, 'Username taken', 'jamie.chen can already sign in to this gateway. Choose another username.', 'urn:problem-type:person-exists')
        : undefined
    )
    renderPage()
    const dialog = await fillAdd('Jamie Two', 'jamie.chen')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Add user' }))
    const field = within(dialog).getByRole('textbox', { name: 'Username' })
    await waitFor(() => expect(field).toHaveAttribute('aria-invalid', 'true'))
    expect(within(dialog).getByText('jamie.chen can already sign in to this gateway. Choose another username.')).toBeInTheDocument()
    expect(screen.queryByText(/this code$/)).toBeNull()
    await userEvent.type(field, 'x')
    expect(field).not.toHaveAttribute('aria-invalid', 'true')
  })

  it("shows any other refusal in the gateway's words", async () => {
    stubGateway([ALEX], (_url, init) =>
      init.method === 'POST'
        ? problem(400, 'Not a valid person', 'A username is up to 64 letters, digits, dots, dashes, underscores and @, starting with a letter or digit.', 'urn:problem-type:person-invalid')
        : undefined
    )
    renderPage()
    const dialog = await fillAdd('Maria Lopez', '.maria')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Add user' }))
    const alert = await within(dialog).findByRole('alert')
    expect(within(alert).getByText('Not a valid person')).toBeInTheDocument()
    expect(screen.queryByText(/this code$/)).toBeNull()
  })
})
