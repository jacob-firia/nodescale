// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The Settings location card when the site location may never have been set.
 *
 * A gateway with no stored location has no coordinates to show, and the card
 * must say so rather than prefill a place: a prefilled 0, 0 would be saved as
 * the site the next time anyone saves the site name or timezone, and every
 * position-derived value and the map would follow that invented point.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import userEvent from '@testing-library/user-event'
import {
  cleanup,
  renderWithProviders,
  screen,
} from '@iot/web-platform/shared/test-utils'
import {
  signInAs,
  signOut,
} from '@iot/web-platform/shared/test-utils/sign-in-as'

// The role table for these routes, pinned here so the tests don't lean on
// the generated table's contents.
vi.mock('../../../shared/api/generated/route-roles.gen', () => ({
  ROUTE_ROLES: {
    'PUT /api/v1/gateway/site-name': 'owner',
    'PUT /api/v1/gateway/location': 'owner',
    'PUT /api/v1/gateway/timezone': 'owner',
  },
}))

const updateLocation = vi.fn()
const updateSiteName = vi.fn()
const updateTimezone = vi.fn()

type Settings = {
  siteName: string | null
  gatewayLat: number | null
  gatewayLng: number | null
  locationSet: boolean
  gatewayTimezone: string
}

let settings: Settings

vi.mock('@iot/web-platform/entities/settings', async importOriginal => ({
  ...(await importOriginal<
    typeof import('@iot/web-platform/entities/settings')
  >()),
  useGatewaySettings: () => ({
    data: settings,
    isLoading: false,
    error: null,
    refetch: vi.fn(),
  }),
}))

vi.mock('../api/site-settings.mutations', () => ({
  useUpdateLocation: () => ({
    mutateAsync: updateLocation,
    error: null,
    reset: vi.fn(),
  }),
  useUpdateSiteName: () => ({
    mutateAsync: updateSiteName,
    error: null,
    reset: vi.fn(),
  }),
  useUpdateTimezone: () => ({
    mutateAsync: updateTimezone,
    error: null,
    reset: vi.fn(),
  }),
}))

const { LocationSection } = await import('./location-section')

const UNSET: Settings = {
  siteName: 'North Field',
  gatewayLat: null,
  gatewayLng: null,
  locationSet: false,
  gatewayTimezone: 'UTC',
}

beforeEach(() => {
  updateLocation.mockReset().mockResolvedValue(undefined)
  updateSiteName.mockReset().mockResolvedValue(undefined)
  updateTimezone.mockReset().mockResolvedValue(undefined)
  settings = UNSET
})

afterEach(() => {
  cleanup()
  signOut()
})

describe('LocationSection', () => {
  describe('when the site location was never set', () => {
    it('says "Location not set"', () => {
      renderWithProviders(<LocationSection />)

      expect(screen.getByText('Location not set')).toBeInTheDocument()
    })

    it('leaves the coordinate boxes empty instead of filling in 0, 0', () => {
      renderWithProviders(<LocationSection />)

      expect(screen.getByLabelText('Latitude')).toHaveValue('')
      expect(screen.getByLabelText('Longitude')).toHaveValue('')
    })

    it('saves the site name without inventing a location', async () => {
      const user = userEvent.setup()
      renderWithProviders(<LocationSection />)

      const name = screen.getByLabelText('Site name')
      await user.clear(name)
      await user.type(name, 'South Field')
      await user.click(screen.getByRole('button', { name: 'Save location' }))

      expect(updateSiteName).toHaveBeenCalledWith('South Field')
      expect(updateLocation).not.toHaveBeenCalled()
    })

    it('refuses half a location', async () => {
      const user = userEvent.setup()
      renderWithProviders(<LocationSection />)

      await user.type(screen.getByLabelText('Latitude'), '40.0979')
      await user.click(screen.getByRole('button', { name: 'Save location' }))

      expect(
        screen.getByText('Enter both latitude and longitude')
      ).toBeInTheDocument()
      expect(updateLocation).not.toHaveBeenCalled()
      expect(updateSiteName).not.toHaveBeenCalled()
    })

    it('sets the location once both coordinates are entered', async () => {
      const user = userEvent.setup()
      renderWithProviders(<LocationSection />)

      await user.type(screen.getByLabelText('Latitude'), '40.0979')
      await user.type(screen.getByLabelText('Longitude'), '-40.0241')
      await user.click(screen.getByRole('button', { name: 'Save location' }))

      expect(updateLocation).toHaveBeenCalledWith({
        gatewayLat: 40.0979,
        gatewayLng: -40.0241,
      })
    })
  })

  describe('when the site location is set', () => {
    beforeEach(() => {
      settings = {
        ...UNSET,
        gatewayLat: 40.0979,
        gatewayLng: -40.0241,
        locationSet: true,
      }
    })

    it('shows the stored coordinates and no "not set" notice', () => {
      renderWithProviders(<LocationSection />)

      expect(screen.getByLabelText('Latitude')).toHaveValue('40.0979')
      expect(screen.getByLabelText('Longitude')).toHaveValue('-40.0241')
      expect(screen.queryByText('Location not set')).not.toBeInTheDocument()
    })

    it('keeps the stored location when the site name is saved', async () => {
      const user = userEvent.setup()
      renderWithProviders(<LocationSection />)

      await user.click(screen.getByRole('button', { name: 'Save location' }))

      expect(updateLocation).toHaveBeenCalledWith({
        gatewayLat: 40.0979,
        gatewayLng: -40.0241,
      })
    })
  })

  describe('for a role that cannot change the site name', () => {
    // Every location control sits in a disabled fieldset for these roles, but
    // a text input draws as disabled only when it is told so; Site name must
    // not look editable among the greyed fields.
    it.each(['viewer', 'operator'] as const)(
      'draws Site name disabled for a %s',
      role => {
        signInAs(role)
        renderWithProviders(<LocationSection />)

        expect(screen.getByLabelText('Site name')).toBeDisabled()
      }
    )

    it('leaves Site name editable for the owner', () => {
      signInAs('owner')
      renderWithProviders(<LocationSection />)

      expect(screen.getByLabelText('Site name')).toBeEnabled()
    })
  })
})

describe('LocationSection by role', () => {
  it('shows an operator the location, disabled, with the reason', () => {
    signInAs('operator')
    renderWithProviders(<LocationSection />)

    for (const label of ['Site name', 'Latitude', 'Longitude']) {
      expect(screen.getByLabelText(label)).toBeDisabled()
    }
    expect(screen.getByRole('button', { name: 'Save location' })).toBeDisabled()
    expect(screen.getByTestId('disabled-reason')).toHaveTextContent(
      'This needs the owner role'
    )
    expect(screen.getByTestId('restriction-notice')).toBeInTheDocument()
  })

  it('lets an owner change and save it', () => {
    signInAs('owner')
    renderWithProviders(<LocationSection />)

    for (const label of ['Site name', 'Latitude', 'Longitude']) {
      expect(screen.getByLabelText(label)).toBeEnabled()
    }
    expect(screen.getByRole('button', { name: 'Save location' })).toBeEnabled()
    expect(screen.queryByTestId('restriction-notice')).not.toBeInTheDocument()
  })
})
