// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * List state survives a drill-in even when the caller forgets.
 *
 * The site list losing its filters was a wiring omission — one consumer out of
 * nine never passed a `navContext`, and because the link only stamped the URL
 * state when a context was supplied, the omission was silent. Wiring that list
 * up fixes today; making the link stamp state unconditionally is what stops the
 * next list from reintroducing it.
 *
 * These tests are the guard on that behaviour: they assert what the destination
 * route actually receives, with and without a context.
 */

import { describe, it, expect, afterEach } from 'vitest'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Routes, Route, useLocation } from 'react-router-dom'
import { renderWithProviders, screen, cleanup } from '../test-utils/render'
import {
  buildNavContext,
  type NavigationContext,
} from '../lib/navigation-context'
import { DeviceNameLink } from './device-name-link'

afterEach(cleanup)

const LIST_URL = '/acme/pumps?search=R1&page=3'

/** Renders whatever navigation state the detail route was handed. */
function DetailProbe() {
  const location = useLocation()
  return (
    <div data-testid="nav-state">{JSON.stringify(location.state ?? null)}</div>
  )
}

async function clickThroughAndReadState(
  navContext?: NavigationContext
): Promise<NavigationContext | null> {
  renderWithProviders(
    <MemoryRouter initialEntries={[LIST_URL]}>
      <Routes>
        <Route
          path="/acme/pumps"
          element={
            <DeviceNameLink
              deviceId="wp-1"
              name="R1-3"
              {...(navContext && { navContext })}
            />
          }
        />
        <Route path="/assets/devices/:id" element={<DetailProbe />} />
      </Routes>
    </MemoryRouter>
  )
  await userEvent.click(screen.getByRole('link', { name: /R1-3/ }))
  const raw = screen.getByTestId('nav-state').textContent
  return JSON.parse(raw ?? 'null') as NavigationContext | null
}

describe('DeviceNameLink navigation state', () => {
  it('carries the list query string when given a context', async () => {
    const state = await clickThroughAndReadState(
      buildNavContext('/acme', [
        { label: 'Acme', to: '/acme' },
        { label: 'Pumps', to: '/acme/pumps' },
      ])
    )

    expect(state?.breadcrumbs.at(-1)?.to).toBe(LIST_URL)
    expect(state?.fromSection).toBe('/acme')
  })

  it('leaves ancestor crumbs alone — the params are not theirs', async () => {
    const state = await clickThroughAndReadState(
      buildNavContext('/acme', [
        { label: 'Acme', to: '/acme' },
        { label: 'Pumps', to: '/acme/pumps' },
      ])
    )

    expect(state?.breadcrumbs[0]?.to).toBe('/acme')
  })

  it('still carries the query string when the caller forgets a context', async () => {
    const state = await clickThroughAndReadState()

    expect(state).not.toBeNull()
    // Generic label, correct destination: the operator keeps their filters.
    expect(state?.breadcrumbs.at(-1)?.label).toBe('Site List')
    expect(state?.breadcrumbs.at(-1)?.to).toBe(`/assets${LIST_URL.slice(
      LIST_URL.indexOf('?')
    )}`)
  })
})
