// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The console's shell around a signed-in page, against a stubbed gateway.
 * The header band holds every page's title, and at its right-hand end the
 * gateway's connection dot with the word "Live" while the meshes are polled
 * on time; below `sm` the band is its own row under the slim top bar. The
 * rail draws the app's brand and its entries in order, an entry only for a
 * role that may use it, and a pack's pages after the app's own. A page's
 * side panel is a bottom sheet below `sm`.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act } from 'react'
import { cleanup, screen, within } from '@testing-library/react'
import { IconLock } from '@tabler/icons-react'

import { useAsideStore } from '../../app/stores/aside-store'
import { useSidebarStore } from '../../app/stores/sidebar-store'
import { composeWebPack } from '../../app/compose-web-pack'
import { clearModulePages } from '../../shared/ui/module-page-slots'
import { renderConsole, TEST_CONSOLE } from '../test-console'

const NOW = new Date()

function iso(offsetMs: number): string {
  return new Date(NOW.getTime() + offsetMs).toISOString()
}

const OWNER = {
  username: 'admin',
  displayName: 'Alex Morgan',
  isAdmin: true,
  role: 'owner',
  can: [],
}

const ANSWERS: Record<string, unknown> = {
  '/api/v1/auth/me': OWNER,
  '/api/v1/gateway/settings': {
    gatewayLat: null,
    gatewayLng: null,
    locationSet: false,
    gatewayTimezone: 'UTC',
    siteName: '',
    siteNotes: null,
    temperatureUnit: 'C',
    lengthUnit: 'm',
    viewModelCacheEnabled: true,
  },
  // Every node answered the last cycle, so the dot is green.
  '/api/v1/gateway/poll-schedule': {
    serverNow: iso(0),
    meshes: [
      {
        mesh: 'subghz',
        protocol: 'wisun',
        completedReplies: 4,
        completedTargets: 4,
        pollReplies: 2,
        pollTargets: 4,
        cycleStartedAt: iso(-5_000),
        nextCycleAt: iso(25_000),
        measuredPeriodSec: 30,
        sweepInProgress: true,
      },
    ],
  },
}

function stubGateway(): void {
  vi.stubGlobal(
    'fetch',
    vi.fn((input: string) => {
      const data = ANSWERS[new URL(input, 'http://x').pathname]
      const ok = data !== undefined
      return Promise.resolve({
        ok,
        status: ok ? 200 : 404,
        statusText: ok ? 'OK' : 'Not Found',
        headers: new Headers({ 'content-type': 'application/json' }),
        json: () =>
          Promise.resolve({
            meta: { requestId: 'r', timestamp: NOW.toISOString() },
            data,
          }),
      })
    })
  )
}

/** Makes the window answer as a phone: below `sm` (48em). */
function asPhone(): void {
  const answer = window.matchMedia.bind(window)
  vi.stubGlobal('matchMedia', (query: string) => {
    const base = answer(query)
    return /max-width:\s*47\.99em/.test(query)
      ? { ...base, matches: true }
      : base
  })
}

async function openThings(): Promise<HTMLElement> {
  renderConsole('/things')
  return screen.findByRole('heading', { level: 2, name: 'Things' })
}

function railLinks(): string[] {
  const nav = screen.getByRole('navigation', { name: 'Main navigation' })
  return within(nav)
    .getAllByRole('link')
    .map(link => link.textContent ?? '')
}

beforeEach(stubGateway)
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  clearModulePages()
  useSidebarStore.setState({ desktopExpanded: true })
  ANSWERS['/api/v1/auth/me'] = OWNER
})

describe('the header band', () => {
  it('shows the page title with the connection dot reading Live at its end', async () => {
    const title = await openThings()

    const live = await screen.findByRole('button', { name: /^Live: / })
    expect(within(live).getByText('Live')).toBeInTheDocument()
    // The dot is part of the title's band, after the title.
    const band = title.closest('[data-page-band]')
    expect(band).not.toBeNull()
    expect(band?.contains(live)).toBe(true)
  })

  it('at 375 puts the title in its own row, not in the top bar', async () => {
    asPhone()
    const title = await openThings()

    const topBar = screen.getByRole('banner')
    expect(topBar.contains(title)).toBe(false)
    expect(title.closest('[data-page-band]')).not.toBeNull()
    expect(
      await screen.findByRole('button', { name: /^Live: / })
    ).toBeInTheDocument()
  })
})

describe('the rail', () => {
  it("draws the app's wordmark, and its mark when collapsed", async () => {
    await openThings()
    expect(screen.getAllByLabelText('ACME').length).toBeGreaterThan(0)
    expect(screen.queryByLabelText('Acme mark')).toBeNull()

    act(() => useSidebarStore.setState({ desktopExpanded: false }))
    expect(screen.getByLabelText('Acme mark')).toBeInTheDocument()
  })

  it("lists the app's entries in its order and lights the page's", async () => {
    await openThings()
    expect(railLinks()).toEqual(['Home', 'Things'])
    const nav = screen.getByRole('navigation', { name: 'Main navigation' })
    expect(within(nav).getByRole('link', { name: 'Things' })).toHaveAttribute(
      'data-active',
      'true'
    )
  })

  it('shows an entry only to a role that may use it', async () => {
    ANSWERS['/api/v1/auth/me'] = { ...OWNER, role: 'viewer', isAdmin: false }
    const nav = [
      ...TEST_CONSOLE.nav,
      {
        to: '/people',
        label: 'People',
        icon: IconLock,
        operation: 'GET /api/v1/users' as const,
      },
    ]
    renderConsole('/things', {}, { ...TEST_CONSOLE, nav })
    await screen.findByRole('heading', { level: 2, name: 'Things' })
    expect(railLinks()).toEqual(['Home', 'Things'])
  })

  it("lists a pack's pages after the app's own", async () => {
    composeWebPack({
      id: 'acme-pack',
      navSections: [
        { id: 'acme-pack', label: 'Pack', items: [{ path: '/pack', label: 'Pack page' }] },
      ],
    })
    await openThings()
    expect(railLinks()).toEqual(['Home', 'Things', 'Pack page'])
  })
})

describe('the side panel', () => {
  it('opens as a bottom sheet below sm', async () => {
    asPhone()
    await openThings()
    act(() => {
      useAsideStore
        .getState()
        .openAside({ title: 'Sensor 7', content: 'Panel body' })
    })
    const sheet = await screen.findByRole('dialog', { name: 'Sensor 7' })
    expect(sheet).toHaveTextContent('Panel body')
    act(() => useAsideStore.getState().reset())
  })
})
