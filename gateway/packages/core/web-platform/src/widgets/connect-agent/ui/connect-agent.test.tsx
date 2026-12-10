// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it, vi } from 'vitest'
import userEvent from '@testing-library/user-event'

import {
  resetEmbedding,
  setEmbedding,
} from '../../../app/stores/embedding-store'
import type { MyAgentKey } from '../../../shared/api/generated/types.gen'
import {
  cleanup,
  renderWithProviders,
  screen,
  within,
} from '../../../shared/test-utils'
import { signInAs, signOut } from '../../../shared/test-utils/sign-in-as'
import { ConnectAgent } from './connect-agent'

// Plain words stand in for the keys: the page shows a key as it gets it, so nothing here needs a
// signed token's shape, and a realistic one would trip the release secret scan.
const KEY = 'first-agent-key-placeholder'
const NEW_KEY = 'rotated-agent-key-placeholder'
// The name the gateway serves with a new key: the line uses it, never the browser's host.
const SERVER_NAME = 'nodescale-north-warehouse'
const DAY = 24 * 60 * 60 * 1000

function myKey(over: Partial<MyAgentKey> = {}): MyAgentKey {
  return {
    actingRole: 'viewer',
    cap: 'viewer',
    createdAt: '2026-11-19T10:00:00Z',
    expiresAt: new Date(Date.now() + 300 * DAY).toISOString(),
    jti: 'k-1',
    lastUsed: new Date(Date.now() - 2 * 60 * 60 * 1000 - 60_000).toISOString(),
    state: 'active',
    ...over,
  }
}

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  })
}

const META = { requestId: 'r', timestamp: '2026-11-20T10:00:00Z' }

interface Gateway {
  /** What /mcp answers: a running host refuses with a Bearer challenge. */
  readonly mcp?: () => Response
  /** Your key's record, or null for none; replaced by a make. */
  key?: MyAgentKey | null
  /** What a make answers; by default the key, made at the asked cap. */
  readonly make?: (cap: string) => Response
  /** What a rotate answers; by default a new key at the same cap, replacing this one. */
  readonly rotate?: (jti: string) => Response
  /** What a turn-off answers; by default the key is turned off. */
  readonly turnOff?: (jti: string) => Response
}

function stubGateway(gw: Gateway = {}): ReturnType<typeof vi.fn> {
  const fetchMock = vi.fn(async (input: string, init?: RequestInit) => {
    const url = String(input)
    if (url.endsWith('/mcp')) {
      return gw.mcp
        ? gw.mcp()
        : new Response(null, {
            status: 401,
            headers: { 'WWW-Authenticate': 'Bearer' },
          })
    }
    if (url.endsWith('/me/agent-key') && init?.method === 'POST') {
      const cap = (JSON.parse(String(init.body)) as { cap: string }).cap
      if (gw.make) return gw.make(cap)
      const made = myKey({
        cap: cap as MyAgentKey['cap'],
        actingRole: cap as MyAgentKey['actingRole'],
        lastUsed: null,
        jti: 'k-2',
      })
      gw.key = made
      return json(201, { meta: META, data: { ...made, token: KEY, serverName: SERVER_NAME } })
    }
    if (url.endsWith('/me/agent-key/rotate') && init?.method === 'POST') {
      const jti = (JSON.parse(String(init.body)) as { jti: string }).jti
      if (gw.rotate) return gw.rotate(jti)
      const fresh = myKey({
        ...gw.key,
        jti: 'k-3',
        createdAt: '2026-11-20T09:00:00Z',
        expiresAt: '2027-11-20T09:00:00Z',
        lastUsed: null,
      })
      gw.key = fresh
      return json(200, { meta: META, data: { ...fresh, token: NEW_KEY, serverName: SERVER_NAME } })
    }
    if (url.includes('/me/agent-key?') && init?.method === 'DELETE') {
      const jti = new URL(url, 'http://gw').searchParams.get('jti') ?? ''
      if (gw.turnOff) return gw.turnOff(jti)
      gw.key = null
      return json(200, { meta: META, data: { sessionsEnded: 1 } })
    }
    if (url.endsWith('/me/agent-key')) {
      return json(200, { meta: META, data: gw.key ?? null })
    }
    return json(404, {
      type: 'about:blank',
      title: 'Not Found',
      status: 404,
      detail: 'none',
    })
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function makeBodies(fetchMock: ReturnType<typeof vi.fn>): unknown[] {
  return fetchMock.mock.calls
    .filter(
      ([url, init]) =>
        String(url).endsWith('/me/agent-key') &&
        (init as RequestInit | undefined)?.method === 'POST'
    )
    .map(([, init]) => JSON.parse(String((init as RequestInit).body)))
}

async function keyCard(): Promise<HTMLElement> {
  const title = await screen.findByText('My Agent Key')
  const card = title.closest('section')
  if (!card) throw new Error('no My Agent Key card')
  return card
}

afterEach(() => {
  cleanup()
  signOut()
  vi.unstubAllGlobals()
  resetEmbedding()
})

describe('Connect an Agent', () => {
  it.each(['viewer', 'operator', 'owner'] as const)(
    'gives a %s the endpoint and their own key',
    async role => {
      stubGateway()
      signInAs(role)
      renderWithProviders(<ConnectAgent />)
      expect(
        screen.getByText(
          'Your agent key lets Claude use this gateway as you, with your role. You have one key; use it on each of your computers.'
        )
      ).toBeInTheDocument()
      expect(await screen.findByText('Running')).toBeInTheDocument()
      expect(
        screen.getByText(
          'Claude connects to this gateway here. The line from your agent key sets this up for you.'
        )
      ).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Copy MCP URL' })).toBeInTheDocument()
      expect(await keyCard()).toBeInTheDocument()
      expect(screen.queryByText('Mint a Token')).not.toBeInTheDocument()
      expect(screen.queryByText('Live Tokens')).not.toBeInTheDocument()
    }
  )

  it('probes the endpoint the way an agent first meets it, with no token', async () => {
    const fetchMock = stubGateway()
    signInAs('viewer')
    renderWithProviders(<ConnectAgent />)
    expect(await screen.findByText('Running')).toBeInTheDocument()
    expect(fetchMock).toHaveBeenCalledWith(`${window.location.origin}/mcp`, {
      method: 'GET',
      credentials: 'omit',
    })
  })

  it('offers no URL when nothing answers at /mcp', async () => {
    stubGateway({ mcp: () => new Response(null, { status: 404 }) })
    signInAs('owner')
    renderWithProviders(<ConnectAgent />)
    expect(await screen.findByText('Not running')).toBeInTheDocument()
    expect(
      screen.queryByText(`${window.location.origin}/mcp`)
    ).not.toBeInTheDocument()
    expect(screen.getByText(/not running its agent host/)).toBeInTheDocument()
  })
})

describe('My Agent Key with no key', () => {
  it('offers an owner both caps, Look only first, and says keys stop at Operator', async () => {
    stubGateway()
    signInAs('owner')
    renderWithProviders(<ConnectAgent />)
    const card = await keyCard()
    expect(
      await within(card).findByText(
        'You have no agent key yet. It works for a year, and stops after 90 days unused.'
      )
    ).toBeInTheDocument()
    const group = within(card).getByRole('radiogroup', { name: 'What may Claude do?' })
    const radios = within(group).getAllByRole('radio')
    expect(radios.map(r => (r as HTMLInputElement).value)).toEqual(['viewer', 'operator'])
    expect(within(group).getByRole('radio', { name: 'Look only (Viewer)' })).toBeChecked()
    expect(within(group).getByRole('radio', { name: 'Look and make changes (Operator)' })).toBeEnabled()
    expect(within(card).getByText('Agent keys stop at Operator, even for owners.')).toBeInTheDocument()
    expect(within(card).getByRole('button', { name: 'Create my key' })).toBeEnabled()
  })

  it('makes a key at the cap chosen', async () => {
    const fetchMock = stubGateway()
    signInAs('operator')
    renderWithProviders(<ConnectAgent />)
    const card = await keyCard()
    const user = userEvent.setup()
    await user.click(await within(card).findByRole('radio', { name: 'Look and make changes (Operator)' }))
    expect(within(card).queryByText(/Agent keys stop at Operator/)).not.toBeInTheDocument()
    await user.click(within(card).getByRole('button', { name: 'Create my key' }))
    await within(card).findByText('Copy this line now')
    expect(makeBodies(fetchMock)).toEqual([{ cap: 'operator' }])
  })

  it('never lets a viewer ask for an Operator key, even by clicking it', async () => {
    const fetchMock = stubGateway()
    signInAs('viewer')
    renderWithProviders(<ConnectAgent />)
    const card = await keyCard()
    const operator = await within(card).findByRole('radio', { name: 'Look and make changes (Operator)' })
    expect(operator).toBeDisabled()
    expect(within(card).getByText('Your role is Viewer, so your key can only look.')).toBeInTheDocument()
    const user = userEvent.setup()
    await user.click(operator)
    expect(operator).not.toBeChecked()
    await user.click(within(card).getByRole('button', { name: 'Create my key' }))
    await within(card).findByText('Copy this line now')
    expect(makeBodies(fetchMock)).toEqual([{ cap: 'viewer' }])
  })

  it("shows the gateway's own words when it refuses to make a key", async () => {
    stubGateway({
      make: () =>
        json(409, {
          type: 'urn:problem-type:agent-key-exists',
          title: 'You have a key',
          status: 409,
          detail: 'You already have a working agent key. Rotate or turn it off first.',
        }),
    })
    signInAs('owner')
    renderWithProviders(<ConnectAgent />)
    const card = await keyCard()
    const user = userEvent.setup()
    await user.click(await within(card).findByRole('button', { name: 'Create my key' }))
    expect(await within(card).findByRole('alert')).toHaveTextContent(
      'You already have a working agent key. Rotate or turn it off first.'
    )
    expect(within(card).queryByText('Copy this line now')).not.toBeInTheDocument()
  })

  it.each([
    ['unused', 'Your agent key stopped after 90 days unused. Make a new one; it works for a year.'],
    ['expired', 'Your agent key expired. Make a new one; it works for a year.'],
  ] as const)('says why a key %s stopped, and offers a new one', async (state, sentence) => {
    stubGateway({ key: myKey({ state }) })
    signInAs('operator')
    renderWithProviders(<ConnectAgent />)
    const card = await keyCard()
    expect(await within(card).findByText(sentence)).toBeInTheDocument()
    expect(within(card).getByRole('button', { name: 'Create my key' })).toBeEnabled()
    expect(within(card).queryByText('Active')).not.toBeInTheDocument()
  })

  it('makes no key through a remote connection, whose address is not the gateway', async () => {
    const fetchMock = stubGateway()
    setEmbedding({ embedded: true, basePath: '/gw/gw-1' })
    signInAs('owner')
    renderWithProviders(<ConnectAgent />)
    expect(screen.getByText('On the site network')).toBeInTheDocument()
    const card = await keyCard()
    expect(await within(card).findByRole('button', { name: 'Create my key' })).toBeDisabled()
    expect(within(card).getByText(/on the site network, so its line/)).toBeInTheDocument()
    expect(
      fetchMock.mock.calls.some(([url]) => String(url).endsWith('/mcp'))
    ).toBe(false)
  })
})

describe('a key just made', () => {
  it('is shown once as the line to paste, with its steps, until Done', async () => {
    stubGateway()
    signInAs('owner')
    renderWithProviders(<ConnectAgent />)
    const card = await keyCard()
    const user = userEvent.setup()
    await user.click(await within(card).findByRole('button', { name: 'Create my key' }))
    expect(await within(card).findByText('Copy this line now')).toBeInTheDocument()
    expect(
      within(card).getByText('It is shown once. Anyone with it can use this gateway as you.')
    ).toBeInTheDocument()
    const line = card.querySelector('[data-secret-once="line"] pre')
    expect(line?.textContent).toBe(
      `claude mcp remove -s user ${SERVER_NAME} 2>/dev/null; ` +
        `claude mcp add --transport http -s user ${SERVER_NAME} ${window.location.origin}/mcp --header "Authorization: Bearer ${KEY}"`
    )
    expect(within(card).getByRole('button', { name: 'Copy the line' })).toBeInTheDocument()
    expect(within(card).getAllByRole('listitem').map(li => li.textContent)).toEqual([
      '1Open Terminal (on Windows, PowerShell).',
      '2Paste the line and press Return.',
      '3Start Claude. Ask it about this gateway.',
    ])
    expect(within(card).queryByRole('radiogroup')).not.toBeInTheDocument()

    await user.click(within(card).getByRole('button', { name: 'Done' }))
    expect(await within(card).findByText('Active')).toBeInTheDocument()
    expect(card.textContent).not.toContain(KEY)
  })
})

describe('a working key', () => {
  it('shows its facts, and Rotate and Turn off, never the key', async () => {
    stubGateway({ key: myKey() })
    signInAs('viewer')
    renderWithProviders(<ConnectAgent />)
    const card = await keyCard()
    expect(await within(card).findByText('Active')).toBeInTheDocument()
    expect(within(card).getByText('Acts as')).toBeInTheDocument()
    expect(within(card).getByText('Viewer')).toBeInTheDocument()
    expect(within(card).getByText('Created')).toBeInTheDocument()
    expect(within(card).getByText('Expires')).toBeInTheDocument()
    expect(within(card).getByText('Last used')).toBeInTheDocument()
    expect(within(card).getByText('2 hours ago')).toBeInTheDocument()
    expect(
      within(card).getByText(
        'New computer, or lost the line? Rotate the key to get a new line. The old line stops working.'
      )
    ).toBeInTheDocument()
    expect(within(card).getByRole('button', { name: 'Rotate key' })).toBeInTheDocument()
    expect(within(card).getByRole('button', { name: 'Turn off' })).toBeInTheDocument()
    expect(within(card).queryByRole('button', { name: 'Create my key' })).not.toBeInTheDocument()
    expect(within(card).queryByRole('radiogroup')).not.toBeInTheDocument()
  })

  it('counts the days left in the Expires row from two weeks before it expires', async () => {
    stubGateway({
      key: myKey({ expiresAt: new Date(Date.now() + 9 * DAY + 60_000).toISOString() }),
    })
    signInAs('operator')
    renderWithProviders(<ConnectAgent />)
    const card = await keyCard()
    // The Expires row counts the days in the warning colour; the key still works.
    const reminder = await within(card).findByText('Expires in 9 days')
    expect(reminder).toHaveAttribute('data-key-status', 'warning')
    expect(reminder.parentElement).toHaveTextContent(/^ExpiresExpires in 9 days$/)
    expect(within(card).getByText('Active')).toBeInTheDocument()
  })

  it('says the role it acts at now, when that is below the cap it was made at', async () => {
    stubGateway({ key: myKey({ cap: 'operator', actingRole: 'viewer' }) })
    signInAs('viewer')
    renderWithProviders(<ConnectAgent />)
    const card = await keyCard()
    expect(await within(card).findByText('Viewer')).toBeInTheDocument()
    expect(within(card).queryByText('Operator')).not.toBeInTheDocument()
  })
})

function callsTo(fetchMock: ReturnType<typeof vi.fn>, method: string, part: string): string[] {
  return fetchMock.mock.calls
    .filter(([url, init]) => String(url).includes(part) && (init as RequestInit | undefined)?.method === method)
    .map(([url, init]) => `${String(url)} ${String((init as RequestInit | undefined)?.body ?? '')}`)
}

/** How many times the page has read the key's record. */
function keyReads(fetchMock: ReturnType<typeof vi.fn>): number {
  return fetchMock.mock.calls.filter(
    ([url, init]) =>
      String(url).endsWith('/me/agent-key') &&
      ((init as RequestInit | undefined)?.method ?? 'GET') === 'GET'
  ).length
}

function conflict(): Response {
  return json(409, {
    type: 'urn:problem-type:agent-key-changed',
    title: 'Conflict',
    status: 409,
    detail: 'Your agent key changed since this page read it. Look again.',
  })
}

describe('rotating my key', () => {
  it('asks first, then shows the new line once, and the new dates after Done', async () => {
    const fetchMock = stubGateway({ key: myKey() })
    signInAs('viewer')
    renderWithProviders(<ConnectAgent />)
    const card = await keyCard()
    await userEvent.click(await within(card).findByRole('button', { name: 'Rotate key' }))

    const ask = await screen.findByRole('dialog', { name: 'Rotate your agent key?' })
    expect(ask).toHaveTextContent(
      'Your old key stops working now, on every computer that uses it. You will get one new line. Paste it on each computer where you use Claude with this gateway.'
    )
    expect(callsTo(fetchMock, 'POST', '/rotate')).toEqual([])
    await userEvent.click(within(ask).getByRole('button', { name: 'Rotate key' }))

    // It names the key the page showed, so a key changed elsewhere is never replaced blind.
    expect(callsTo(fetchMock, 'POST', '/rotate')).toEqual([
      expect.stringMatching(/\/me\/agent-key\/rotate \{"jti":"k-1"\}$/),
    ])
    expect(await within(card).findByText('Copy your new line now')).toBeInTheDocument()
    expect(within(card).getByText(/Your old line stopped working/)).toBeInTheDocument()
    expect(card).toHaveTextContent(`Authorization: Bearer ${NEW_KEY}`)
    expect(card).toHaveTextContent(`-s user ${SERVER_NAME} ${window.location.origin}/mcp`)
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()

    await userEvent.click(within(card).getByRole('button', { name: 'Done' }))
    expect(await within(card).findByText('20 Nov 2027')).toBeInTheDocument()
    expect(card).not.toHaveTextContent(NEW_KEY)
  })

  it('changes nothing when cancelled', async () => {
    const fetchMock = stubGateway({ key: myKey() })
    signInAs('operator')
    renderWithProviders(<ConnectAgent />)
    const card = await keyCard()
    await userEvent.click(await within(card).findByRole('button', { name: 'Rotate key' }))
    const ask = await screen.findByRole('dialog', { name: 'Rotate your agent key?' })
    await userEvent.click(within(ask).getByRole('button', { name: 'Cancel' }))
    expect(callsTo(fetchMock, 'POST', '/rotate')).toEqual([])
    expect(within(card).getByText('Active')).toBeInTheDocument()
  })

  it('keeps the key and says why when the key changed in another tab, then reads it again', async () => {
    const fetchMock = stubGateway({ key: myKey(), rotate: conflict })
    signInAs('viewer')
    renderWithProviders(<ConnectAgent />)
    const card = await keyCard()
    await userEvent.click(await within(card).findByRole('button', { name: 'Rotate key' }))
    const ask = await screen.findByRole('dialog', { name: 'Rotate your agent key?' })
    const reads = keyReads(fetchMock)
    await userEvent.click(within(ask).getByRole('button', { name: 'Rotate key' }))

    expect(await within(ask).findByRole('alert')).toHaveTextContent(
      'Your agent key changed since this page read it. Look again.'
    )
    expect(within(card).queryByText('Copy your new line now')).not.toBeInTheDocument()
    expect(card).not.toHaveTextContent(NEW_KEY)
    await vi.waitFor(() => expect(keyReads(fetchMock)).toBeGreaterThan(reads))
  })

  it('keeps the key and says so when the gateway cannot be reached', async () => {
    stubGateway({
      key: myKey(),
      rotate: () => {
        throw new TypeError('Failed to fetch')
      },
    })
    signInAs('viewer')
    renderWithProviders(<ConnectAgent />)
    const card = await keyCard()
    await userEvent.click(await within(card).findByRole('button', { name: 'Rotate key' }))
    const ask = await screen.findByRole('dialog', { name: 'Rotate your agent key?' })
    await userEvent.click(within(ask).getByRole('button', { name: 'Rotate key' }))
    expect(await within(ask).findByRole('alert')).toHaveTextContent(
      'The gateway did not rotate your key.'
    )
    expect(within(card).getByText('Active')).toBeInTheDocument()
  })
})

describe('turning off my key', () => {
  it('asks first, then offers Create my key again', async () => {
    const fetchMock = stubGateway({ key: myKey() })
    signInAs('viewer')
    renderWithProviders(<ConnectAgent />)
    const card = await keyCard()
    await userEvent.click(await within(card).findByRole('button', { name: 'Turn off' }))

    const ask = await screen.findByRole('dialog', { name: 'Turn off your agent key?' })
    expect(ask).toHaveTextContent(
      'Claude stops working with this gateway until you make a new key.'
    )
    expect(within(ask).getByRole('button', { name: 'Cancel' })).toBeInTheDocument()
    expect(callsTo(fetchMock, 'DELETE', '/me/agent-key')).toEqual([])
    await userEvent.click(within(ask).getByRole('button', { name: 'Turn off' }))

    expect(callsTo(fetchMock, 'DELETE', '/me/agent-key')).toEqual([
      expect.stringMatching(/\/me\/agent-key\?jti=k-1 $/),
    ])
    expect(await within(card).findByRole('button', { name: 'Create my key' })).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('keeps the key and says why when the gateway refuses', async () => {
    stubGateway({ key: myKey(), turnOff: conflict })
    signInAs('operator')
    renderWithProviders(<ConnectAgent />)
    const card = await keyCard()
    await userEvent.click(await within(card).findByRole('button', { name: 'Turn off' }))
    const ask = await screen.findByRole('dialog', { name: 'Turn off your agent key?' })
    await userEvent.click(within(ask).getByRole('button', { name: 'Turn off' }))
    expect(await within(ask).findByRole('alert')).toHaveTextContent('Your agent key changed')
    expect(within(card).queryByRole('button', { name: 'Create my key' })).not.toBeInTheDocument()
  })

  it('sends a key id that would break the address as one encoded value', async () => {
    const fetchMock = stubGateway({ key: myKey({ jti: 'a&jti=b' }) })
    signInAs('viewer')
    renderWithProviders(<ConnectAgent />)
    const card = await keyCard()
    await userEvent.click(await within(card).findByRole('button', { name: 'Turn off' }))
    const ask = await screen.findByRole('dialog', { name: 'Turn off your agent key?' })
    await userEvent.click(within(ask).getByRole('button', { name: 'Turn off' }))
    const [call] = callsTo(fetchMock, 'DELETE', '/me/agent-key')
    expect(new URL(String(call).trim(), 'http://gw').searchParams.getAll('jti')).toEqual(['a&jti=b'])
  })
})
