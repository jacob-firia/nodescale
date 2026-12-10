// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it, vi } from 'vitest'
import { renderWithProviders, screen, cleanup } from '../test-utils/render'
import { useAuthStore, type AuthUser } from '../../app/stores/auth-store'
import { resetEmbedding, useEmbeddingStore } from '../../app/stores/embedding-store'
import { signInAs, signOut } from '../test-utils/sign-in-as'
import { DisabledReason, DisabledReasonView } from './disabled-reason'
import {
  RestrictionNotice,
  RestrictionNoticeView,
  RoleRestrictionNotice,
  restrictionNoticeText,
  viewOnlyText,
} from './restriction-notice'

vi.mock('../api/generated/route-roles.gen', () => ({
  ROUTE_ROLES: {
    'GET /api/v1/nodes': 'viewer',
    'POST /api/v1/nodes/bulk/identify': 'operator',
    'PUT /api/v1/gateway/settings': 'owner',
    'POST /api/v1/users': 'owner',
    'POST /api/v1/firmware/rollouts': 'operator',
  },
}))

const VIEW_ONLY_SENTENCE =
  'You are signed in as viewer, so you can look but not change anything here.'

function signIn(role: AuthUser['role']): void {
  useAuthStore.setState({
    user: { username: 'u', displayName: 'U', isAdmin: false, role },
    isAuthenticated: true,
  })
}

afterEach(() => {
  cleanup()
  useAuthStore.setState({ user: null, isAuthenticated: false })
  signOut()
  resetEmbedding()
})

describe('restrictionNoticeText', () => {
  it('is null when no role is known', () => {
    expect(restrictionNoticeText(null)).toBeNull()
    expect(
      restrictionNoticeText(null, 'PUT /api/v1/gateway/settings')
    ).toBeNull()
  })

  it('without an operation, shows only for a viewer', () => {
    expect(restrictionNoticeText('viewer')).toBe(VIEW_ONLY_SENTENCE)
    expect(viewOnlyText()).toBe(VIEW_ONLY_SENTENCE)
    expect(restrictionNoticeText('operator')).toBeNull()
    expect(restrictionNoticeText('owner')).toBeNull()
  })

  it('with an operation, shows when the role may not do it', () => {
    expect(
      restrictionNoticeText('operator', 'PUT /api/v1/gateway/settings')
    ).toBe('This needs the owner role. You are signed in as operator.')
    expect(
      restrictionNoticeText('viewer', 'POST /api/v1/nodes/bulk/identify')
    ).toBe(
      'This needs the operator role or higher. You are signed in as viewer.'
    )
    expect(
      restrictionNoticeText('owner', 'PUT /api/v1/gateway/settings')
    ).toBeNull()
    expect(
      restrictionNoticeText('viewer', 'GET /api/v1/nodes')
    ).toBeNull()
  })
})

describe('RestrictionNotice', () => {
  it('shows "View only" and the sentence to a viewer', () => {
    signIn('viewer')
    renderWithProviders(<RestrictionNotice />)
    const notice = screen.getByTestId('restriction-notice')
    expect(notice).toHaveAttribute('role', 'status')
    expect(screen.getByText('View only')).toBeInTheDocument()
    expect(screen.getByText(VIEW_ONLY_SENTENCE)).toBeInTheDocument()
  })

  it('shows nothing to an operator', () => {
    signIn('operator')
    renderWithProviders(<RestrictionNotice />)
    expect(screen.queryByTestId('restriction-notice')).not.toBeInTheDocument()
  })

  it('shows nothing when no role is known', () => {
    renderWithProviders(<RestrictionNotice />)
    expect(screen.queryByTestId('restriction-notice')).not.toBeInTheDocument()
  })

  it('shows nothing when the payload has no role', () => {
    signIn(undefined)
    renderWithProviders(<RestrictionNotice />)
    expect(screen.queryByTestId('restriction-notice')).not.toBeInTheDocument()
  })

  it('shows the refusal sentence for an operation the role may not do', () => {
    signIn('operator')
    renderWithProviders(
      <RestrictionNotice operation="PUT /api/v1/gateway/settings" />
    )
    expect(screen.getByTestId('restriction-notice')).toBeInTheDocument()
    expect(
      screen.getByText(
        'This needs the owner role. You are signed in as operator.'
      )
    ).toBeInTheDocument()
  })

  it('shows nothing for an operation the role may do', () => {
    signIn('owner')
    renderWithProviders(
      <RestrictionNotice operation="PUT /api/v1/gateway/settings" />
    )
    expect(screen.queryByTestId('restriction-notice')).not.toBeInTheDocument()
  })

  it('lets children and title replace the defaults', () => {
    signIn('viewer')
    renderWithProviders(
      <RestrictionNotice title="Read only">
        Ask an operator to change the schedule.
      </RestrictionNotice>
    )
    expect(screen.getByText('Read only')).toBeInTheDocument()
    expect(
      screen.getByText('Ask an operator to change the schedule.')
    ).toBeInTheDocument()
    expect(screen.queryByText(VIEW_ONLY_SENTENCE)).not.toBeInTheDocument()
    expect(screen.queryByText('View only')).not.toBeInTheDocument()
  })

  it('shows to a viewer the host page reports, whose payload carries no role', () => {
    useEmbeddingStore.setState({ embedded: true, hostRole: 'viewer' })
    renderWithProviders(<RestrictionNotice />)
    expect(screen.getByText(VIEW_ONLY_SENTENCE)).toBeInTheDocument()
  })
})

const OWNER_ONLY = 'POST /api/v1/users' as const
const OPERATOR_UP = 'POST /api/v1/firmware/rollouts' as const

describe('RoleRestrictionNotice', () => {
  it.each(['viewer', 'operator'] as const)('tells a %s the role held, the role needed and who to ask', role => {
    signInAs(role)
    renderWithProviders(<RoleRestrictionNotice operation={OWNER_ONLY}>Add a person who signs in.</RoleRestrictionNotice>)
    expect(screen.getByText('Owners only')).toBeInTheDocument()
    expect(screen.getByText('Add a person who signs in.')).toBeInTheDocument()
    expect(screen.getByText(new RegExp(`signed in as ${role}, so you can't use this. Ask an owner`))).toBeInTheDocument()
  })

  it('shows nothing to a role that may use the screen', () => {
    signInAs('operator')
    const { container } = renderWithProviders(<RoleRestrictionNotice operation={OPERATOR_UP} />)
    expect(container.querySelector('[data-restriction-notice]')).toBeNull()
  })

  it('names the operator role as one that can help with an operator screen', () => {
    renderWithProviders(<RestrictionNoticeView need="operator" held="viewer" />)
    expect(screen.getByText('Operators only')).toBeInTheDocument()
    expect(screen.getByText(/Ask an operator or owner/)).toBeInTheDocument()
  })
})

describe('DisabledReason as a line', () => {
  it('says which role a disabled control needs, on screen', () => {
    signInAs('viewer')
    renderWithProviders(<DisabledReason operation={OPERATOR_UP} subject="this" id="why" />)
    const line = screen.getByText("Your role can't change this; it needs the operator role.")
    expect(line).toHaveAttribute('id', 'why')
  })

  it('says nothing to a role that may use the control', () => {
    signInAs('owner')
    const { container } = renderWithProviders(<DisabledReason operation={OPERATOR_UP} />)
    expect(container.querySelector('[data-disabled-reason]')).toBeNull()
  })

  it('names what the control does when "change" would not say it', () => {
    signInAs('viewer')
    renderWithProviders(<DisabledReason operation={OPERATOR_UP} action="identify devices" />)
    expect(screen.getByText("Your role can't identify devices; it needs the operator role.")).toBeInTheDocument()
  })

  it('reads the same as the role-gated fieldset line', () => {
    renderWithProviders(<DisabledReasonView need="owner" />)
    expect(screen.getByText(/need the owner role/)).toBeInTheDocument()
  })
})
