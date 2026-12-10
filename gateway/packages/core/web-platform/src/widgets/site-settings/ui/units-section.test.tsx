// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The measurement-units card by role: the gateway keeps the units for the
 * whole site, so only a role it lets write them gets a live choice.
 */

import { describe, it, expect, vi, afterEach } from 'vitest'
import {
  cleanup,
  renderWithProviders,
  screen,
} from '@iot/web-platform/shared/test-utils'

import { useAuthStore } from '../../../app/stores/auth-store'
import type { Role } from '../../../shared/lib/roles'

// The role table for this route, pinned here so the tests don't lean on the
// generated table's contents.
vi.mock('../../../shared/api/generated/route-roles.gen', () => ({
  ROUTE_ROLES: { 'PUT /api/v1/gateway/display-units': 'owner' },
}))

vi.mock('../../../entities/settings', async importOriginal => ({
  ...(await importOriginal<typeof import('../../../entities/settings')>()),
  useGatewaySettings: () => ({
    data: { temperatureUnit: 'F', lengthUnit: 'ft' },
    isPending: false,
  }),
}))

vi.mock('../api/site-settings.mutations', () => ({
  useUpdateDisplayUnits: () => ({
    mutate: vi.fn(),
    isPending: false,
    error: null,
  }),
}))

const { UnitsSection } = await import('./units-section')

function signInAs(role: Role): void {
  useAuthStore.setState({
    user: { username: 'u', displayName: 'u', isAdmin: role === 'owner', role },
    isAuthenticated: true,
  })
}

afterEach(() => {
  cleanup()
  useAuthStore.setState({ user: null, isAuthenticated: false })
})

describe('UnitsSection by role', () => {
  it('shows an operator the units, disabled, with the reason', () => {
    signInAs('operator')
    renderWithProviders(<UnitsSection />)

    for (const radio of screen.getAllByRole('radio')) {
      expect(radio).toBeDisabled()
    }
    expect(screen.getByTestId('disabled-reason')).toHaveTextContent(
      'This needs the owner role'
    )
  })

  it('lets an owner choose them', () => {
    signInAs('owner')
    renderWithProviders(<UnitsSection />)

    for (const radio of screen.getAllByRole('radio')) {
      expect(radio).toBeEnabled()
    }
    expect(screen.queryByTestId('disabled-reason')).not.toBeInTheDocument()
  })
})
