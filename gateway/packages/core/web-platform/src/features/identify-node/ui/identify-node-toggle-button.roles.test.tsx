// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The Identify button hides itself from a role that may not identify (a
 * viewer), so every screen that draws it is covered, gated there or not.
 */
import { afterEach, describe, expect, it } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import {
  renderWithProviders,
  screen,
  cleanup,
} from '../../../shared/test-utils/render'
import { useAuthStore, type AuthUser } from '../../../app/stores/auth-store'
import { IdentifyToggleButton } from './identify-node-toggle-button'

function signInAs(role: 'viewer' | 'operator'): void {
  useAuthStore.setState({
    user: { username: 'u', isAdmin: false, role } as AuthUser,
    isAuthenticated: true,
  })
}

function draw(): void {
  renderWithProviders(
    <MemoryRouter>
      <IdentifyToggleButton nodeId="N-1" doId={false} isOnline />
    </MemoryRouter>
  )
}

describe('IdentifyToggleButton by role', () => {
  afterEach(() => {
    cleanup()
    useAuthStore.setState({ user: null, isAuthenticated: false })
  })

  it('is not drawn for a viewer', () => {
    signInAs('viewer')
    draw()
    expect(screen.queryByRole('button', { name: /identify/i })).toBeNull()
  })

  it('is drawn for an operator', () => {
    signInAs('operator')
    draw()
    expect(
      screen.getByRole('button', { name: /identify/i })
    ).toBeInTheDocument()
  })
})
