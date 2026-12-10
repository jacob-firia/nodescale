// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The site-notes card, at the level an operator experiences it.
 *
 * What these pin is the behaviour that makes the card trustworthy rather than
 * the markup: read mode is the resting state, a refetch cannot overwrite what
 * somebody is typing, cancel really discards, and clearing sends null so the
 * card returns to the empty hint instead of showing an emptied-out box.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import userEvent from '@testing-library/user-event'
import {
  cleanup,
  renderWithProviders,
  screen,
} from '@iot/web-platform/shared/test-utils'

import { useAuthStore } from '../../../app/stores/auth-store'
import type { Role } from '../../../shared/lib/roles'

// The role table for these routes, pinned here so the tests don't lean on
// the generated table's contents.
vi.mock('../../../shared/api/generated/route-roles.gen', () => ({
  ROUTE_ROLES: {
    'PUT /api/v1/gateway/site-notes': 'owner',
  },
}))

function signInAs(role: Role): void {
  useAuthStore.setState({
    user: { username: 'u', displayName: 'u', isAdmin: role === 'owner', role },
    isAuthenticated: true,
  })
}

const mockMutateAsync = vi.fn()
const mockReset = vi.fn()
let settings: { siteNotes: string | null } | undefined = { siteNotes: null }
let settingsError: Error | null = null

// The settings entity moved into the web platform; the section imports it
// from that barrel, so the mock has to name the barrel too. `importOriginal`
// preserves the rest of it.
vi.mock('@iot/web-platform/entities/settings', async importOriginal => ({
  ...(await importOriginal<
    typeof import('@iot/web-platform/entities/settings')
  >()),
  useGatewaySettings: () => ({
    data: settings,
    isLoading: settings === undefined && !settingsError,
    error: settingsError,
    refetch: vi.fn(),
  }),
}))

vi.mock('../api/site-settings.mutations', () => ({
  useUpdateSiteNotes: () => ({
    mutateAsync: mockMutateAsync,
    reset: mockReset,
    isPending: false,
    error: null,
  }),
}))

const { SiteNotesSection } = await import('./site-notes-section')

beforeEach(() => {
  mockMutateAsync.mockReset().mockResolvedValue(undefined)
  mockReset.mockReset()
  settings = { siteNotes: null }
  settingsError = null
})

afterEach(() => {
  cleanup()
  useAuthStore.setState({ user: null, isAuthenticated: false })
})

describe('SiteNotesSection', () => {
  describe('when nobody has written one', () => {
    it('says what the box is for rather than showing an empty area', () => {
      renderWithProviders(<SiteNotesSection />)

      expect(screen.getByText(/No site notes yet/)).toBeInTheDocument()
    })

    it('still offers the pencil', () => {
      renderWithProviders(<SiteNotesSection />)

      expect(
        screen.getByRole('button', { name: /edit site notes/i })
      ).toBeInTheDocument()
    })
  })

  describe('when there is one', () => {
    beforeEach(() => {
      settings = {
        siteNotes: 'Sam Ortiz — (806) 555-0142\nGate code: 4482#',
      }
    })

    it('reads it out, not into a textarea', () => {
      // Read mode is the resting state: the card is opened to be read far more
      // often than to be edited.
      renderWithProviders(<SiteNotesSection />)

      expect(screen.getByText(/Gate code: 4482#/)).toBeInTheDocument()
      expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
    })

    it('makes the phone number tappable', () => {
      renderWithProviders(<SiteNotesSection />)

      expect(screen.getByRole('link')).toHaveAttribute('href', 'tel:8065550142')
    })
  })

  describe('editing', () => {
    beforeEach(() => {
      settings = { siteNotes: 'original text' }
    })

    it('opens with what is stored', async () => {
      const user = userEvent.setup()
      renderWithProviders(<SiteNotesSection />)

      await user.click(screen.getByRole('button', { name: /edit site notes/i }))

      expect(screen.getByRole('textbox')).toHaveValue('original text')
    })

    it('saves what was typed', async () => {
      const user = userEvent.setup()
      renderWithProviders(<SiteNotesSection />)

      await user.click(screen.getByRole('button', { name: /edit site notes/i }))
      await user.clear(screen.getByRole('textbox'))
      await user.type(screen.getByRole('textbox'), 'new text')
      await user.click(screen.getByRole('button', { name: /^save$/i }))

      expect(mockMutateAsync).toHaveBeenCalledWith('new text')
    })

    it('sends null when the note is cleared', async () => {
      // Not "": the API stores blank as absent so the card shows its hint
      // again rather than rendering as edited-then-cleared.
      const user = userEvent.setup()
      renderWithProviders(<SiteNotesSection />)

      await user.click(screen.getByRole('button', { name: /edit site notes/i }))
      await user.clear(screen.getByRole('textbox'))
      await user.click(screen.getByRole('button', { name: /^save$/i }))

      expect(mockMutateAsync).toHaveBeenCalledWith(null)
    })

    it('sends null when only whitespace is left', async () => {
      const user = userEvent.setup()
      renderWithProviders(<SiteNotesSection />)

      await user.click(screen.getByRole('button', { name: /edit site notes/i }))
      await user.clear(screen.getByRole('textbox'))
      await user.type(screen.getByRole('textbox'), '   ')
      await user.click(screen.getByRole('button', { name: /^save$/i }))

      expect(mockMutateAsync).toHaveBeenCalledWith(null)
    })

    it('cancel discards the edit and writes nothing', async () => {
      const user = userEvent.setup()
      renderWithProviders(<SiteNotesSection />)

      await user.click(screen.getByRole('button', { name: /edit site notes/i }))
      await user.clear(screen.getByRole('textbox'))
      await user.type(screen.getByRole('textbox'), 'abandoned')
      await user.click(screen.getByRole('button', { name: /cancel/i }))

      expect(mockMutateAsync).not.toHaveBeenCalled()
      expect(screen.getByText('original text')).toBeInTheDocument()
    })

    it('returns to read mode after saving', async () => {
      const user = userEvent.setup()
      renderWithProviders(<SiteNotesSection />)

      await user.click(screen.getByRole('button', { name: /edit site notes/i }))
      await user.click(screen.getByRole('button', { name: /^save$/i }))

      expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
    })
  })

  describe('when it fails to load', () => {
    it('says so and offers a retry rather than an empty card', () => {
      settings = undefined
      settingsError = new Error('network down')

      renderWithProviders(<SiteNotesSection />)

      expect(screen.getByText(/Unable to load site notes/)).toBeInTheDocument()
      expect(
        screen.getByRole('button', { name: /try again/i })
      ).toBeInTheDocument()
    })
  })
})

describe('SiteNotesSection by role', () => {
  beforeEach(() => {
    settings = { siteNotes: 'Gate code: 4482#' }
  })

  it('lets a viewer read the note but not edit it', () => {
    signInAs('viewer')
    renderWithProviders(<SiteNotesSection />)

    expect(screen.getByText(/Gate code: 4482#/)).toBeInTheDocument()
    expect(
      screen.queryByRole('button', { name: /edit site notes/i })
    ).not.toBeInTheDocument()
  })

  it('shows a note hidden from a viewer as the plain marker, with no links', () => {
    settings = { siteNotes: '••••••' }
    signInAs('viewer')
    const { container } = renderWithProviders(<SiteNotesSection />)

    expect(container.querySelector('[data-redacted]')?.textContent).toBe(
      '••••••'
    )
    expect(container.querySelector('a')).toBeNull()
    expect(
      screen.queryByRole('button', { name: /edit site notes/i })
    ).not.toBeInTheDocument()
  })

  it('offers an owner the pencil', () => {
    signInAs('owner')
    renderWithProviders(<SiteNotesSection />)

    expect(
      screen.getByRole('button', { name: /edit site notes/i })
    ).toBeInTheDocument()
  })
})
