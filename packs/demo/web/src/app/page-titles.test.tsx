// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Every page names itself on the browser tab: "<page> | NodeScale".
 * With the app's name alone on every tab, an operator with
 * several tabs open cannot tell them apart.
 *
 * Each route below renders signed in, and its title must settle on the
 * page's own. A new route with no title of its own fails the last test: it
 * walks the route table, so a route added without a row here fails too.
 */
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { render, waitFor } from '@testing-library/react'
import { QueryClient } from '@tanstack/react-query'
import { createMemoryRouter, RouterProvider, type RouteObject } from 'react-router-dom'
import { registerAppName } from '@iot/web-platform/shared/hooks'
import { AppProviders } from './app'
import { demoBrand } from './brand'
import { buildRoutes } from './router'

const APP = demoBrand.appName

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

const ANSWERS: Record<string, unknown> = {
  '/api/v1/auth/me': ME,
  '/api/v1/gateway/settings': SETTINGS,
}

// Signed in; every other request answers 404, which each page shows as its
// own state. A page's title must not wait on its data.
function stubSignedIn(): void {
  vi.stubGlobal(
    'fetch',
    vi.fn((input: string | URL | Request) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url
      const data = ANSWERS[url]
      const ok = data !== undefined
      return Promise.resolve({
        ok,
        status: ok ? 200 : 404,
        statusText: ok ? 'OK' : 'Not Found',
        headers: new Headers({ 'content-type': 'application/json' }),
        json: () =>
          Promise.resolve({
            meta: { requestId: 'r', timestamp: '2026-11-20T00:00:00Z' },
            data,
          }),
      })
    })
  )
}

/** Each route's path, a URL that reaches it, and the title its tab shows. */
const TITLES: ReadonlyArray<readonly [route: string, url: string, title: string]> = [
  ['/login', '/login', 'Sign in'],
  ['/welcome', '/welcome', 'Set your password'],
  ['/', '/', 'Dashboard'],
  ['devices', '/devices', 'Site List'],
  ['devices/map', '/devices/map', 'Site Map'],
  // Before the device loads (here it never does), the page is "Device".
  ['devices/:id', '/devices/node-1', 'Device'],
  ['devices/:id/:tab', '/devices/node-1/settings', 'Device'],
  ['firmware/:tab?', '/firmware', 'Firmware'],
  ['firmware/broadcast', '/firmware/broadcast', 'Firmware'],
  ['firmware/rollouts/:rolloutId', '/firmware/rollouts/r-1', 'Firmware'],
  ['alarms', '/alarms', 'Alarms'],
  ['settings', '/settings', 'Settings'],
  ['settings/:section', '/settings/mesh', 'Settings'],
  ['agents', '/agents', 'Connect an Agent'],
  ['users', '/users', 'Users'],
  ['*', '/no-such-page', 'Not found'],
]

/**
 * Every path in the route table: the signed-in layout's children by their own
 * path, and a page's own children (the device page's tabs) under the page's.
 */
function routePaths(routes: readonly RouteObject[], parent?: string): string[] {
  return routes.flatMap(route => {
    if (route.index) return [parent ?? '/']
    const own = route.path ?? ''
    const path = parent === undefined || parent === '/' ? own : `${parent}/${own}`
    if (route.children) return routePaths(route.children, path)
    return path ? [path] : []
  })
}

beforeAll(() => registerAppName(APP))

beforeEach(() => {
  stubSignedIn()
  document.title = ''
})

afterEach(() => vi.unstubAllGlobals())

describe('the reference console names each page on its tab', () => {
  it.each(TITLES)('%s (%s) is "%s | app"', async (_route, url, title) => {
    const router = createMemoryRouter(buildRoutes(), { initialEntries: [url] })
    render(
      <AppProviders client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <RouterProvider router={router} />
      </AppProviders>
    )
    await waitFor(() => expect(document.title).toBe(`${title} | ${APP}`), {
      timeout: 4000,
    })
  })

  it('has a title for every route in the table', () => {
    // The design system page is development's alone and is not a page an
    // operator opens, so it needs no tab title.
    const paths = routePaths(buildRoutes()).filter(p => p !== '/design-system')
    expect(paths.sort()).toEqual(TITLES.map(([route]) => route).sort())
  })
})
