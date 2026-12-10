// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it, vi } from 'vitest'
import { Button } from '@mantine/core'
import { renderWithProviders, screen, cleanup } from '../test-utils/render'
import { useAuthStore, type AuthUser } from '../../app/stores/auth-store'
import { resetEmbedding } from '../../app/stores/embedding-store'
import { DisabledReason } from './disabled-reason'

vi.mock('../api/generated/route-roles.gen', () => ({
  ROUTE_ROLES: {
    'GET /api/v1/nodes': 'viewer',
    'POST /api/v1/nodes/bulk/identify': 'operator',
    'PUT /api/v1/gateway/settings': 'owner',
  },
}))

const OPERATOR_REFUSAL =
  'This needs the operator role or higher. You are signed in as viewer.'

function signIn(role: AuthUser['role']): void {
  useAuthStore.setState({
    user: { username: 'u', displayName: 'U', isAdmin: false, role },
    isAuthenticated: true,
  })
}

afterEach(() => {
  cleanup()
  useAuthStore.setState({ user: null, isAuthenticated: false })
  resetEmbedding()
})

describe('DisabledReason with a reason', () => {
  it('renders the child unwrapped when the reason is null', () => {
    renderWithProviders(
      <DisabledReason reason={null}>
        <Button>Start</Button>
      </DisabledReason>
    )
    expect(screen.getByRole('button', { name: 'Start' })).toBeEnabled()
    expect(screen.queryByTestId('disabled-reason')).not.toBeInTheDocument()
  })

  it('renders the child unwrapped when the reason is undefined', () => {
    renderWithProviders(
      <DisabledReason reason={undefined}>
        <Button>Start</Button>
      </DisabledReason>
    )
    expect(screen.queryByTestId('disabled-reason')).not.toBeInTheDocument()
  })

  it('wraps the child and names the reason for a screen reader', () => {
    renderWithProviders(
      <DisabledReason reason="Updates are off during commissioning.">
        <Button disabled>Start</Button>
      </DisabledReason>
    )
    const wrapper = screen.getByTestId('disabled-reason')
    expect(wrapper).toHaveAccessibleDescription(
      'Updates are off during commissioning.'
    )
    const describedBy = wrapper.getAttribute('aria-describedby')
    expect(describedBy).toBeTruthy()
    const hidden = document.getElementById(describedBy as string)
    expect(hidden).toHaveTextContent('Updates are off during commissioning.')
    expect(wrapper).toContainElement(
      screen.getByRole('button', { name: 'Start' })
    )
  })

  it('passes whether a reason is set to a render-prop child', () => {
    renderWithProviders(
      <DisabledReason reason="Off.">
        {disabled => <Button disabled={disabled}>Start</Button>}
      </DisabledReason>
    )
    expect(screen.getByRole('button', { name: 'Start' })).toBeDisabled()
  })
})

describe('DisabledReason with an operation', () => {
  it('disables the child for a viewer and gives the refusal', () => {
    signIn('viewer')
    const child = vi.fn((disabled: boolean) => (
      <Button disabled={disabled}>Start</Button>
    ))
    renderWithProviders(
      <DisabledReason operation="POST /api/v1/nodes/bulk/identify">
        {child}
      </DisabledReason>
    )
    expect(child).toHaveBeenLastCalledWith(true)
    expect(screen.getByRole('button', { name: 'Start' })).toBeDisabled()
    expect(screen.getByTestId('disabled-reason')).toHaveAccessibleDescription(
      OPERATOR_REFUSAL
    )
  })

  it('enables the child for an owner, unwrapped', () => {
    signIn('owner')
    const child = vi.fn((disabled: boolean) => (
      <Button disabled={disabled}>Start</Button>
    ))
    renderWithProviders(
      <DisabledReason operation="POST /api/v1/nodes/bulk/identify">
        {child}
      </DisabledReason>
    )
    expect(child).toHaveBeenLastCalledWith(false)
    expect(screen.getByRole('button', { name: 'Start' })).toBeEnabled()
    expect(screen.queryByTestId('disabled-reason')).not.toBeInTheDocument()
  })

  it('enables the child when no role is known', () => {
    renderWithProviders(
      <DisabledReason operation="PUT /api/v1/gateway/settings">
        {disabled => <Button disabled={disabled}>Save</Button>}
      </DisabledReason>
    )
    expect(screen.getByRole('button', { name: 'Save' })).toBeEnabled()
  })
})
