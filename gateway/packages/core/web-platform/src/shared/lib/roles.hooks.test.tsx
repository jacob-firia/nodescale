// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it, vi } from 'vitest'
import { renderHook } from '@testing-library/react'
import { useAuthStore, type AuthUser } from '../../app/stores/auth-store'
import {
  resetEmbedding,
  useEmbeddingStore,
} from '../../app/stores/embedding-store'
import {
  useIsViewOnly,
  useRole,
  useRoleMayDo,
  useRoleRestriction,
  type Role,
} from './roles'

vi.mock('../api/generated/route-roles.gen', () => ({
  ROUTE_ROLES: {
    'GET /api/v1/nodes': 'viewer',
    'POST /api/v1/nodes/bulk/identify': 'operator',
    'PUT /api/v1/gateway/settings': 'owner',
  },
}))

function signIn(role: AuthUser['role']): void {
  useAuthStore.setState({
    user: { username: 'u', displayName: 'U', isAdmin: false, role },
    isAuthenticated: true,
  })
}

function host(embedded: boolean, hostRole: Role | null): void {
  useEmbeddingStore.setState({ embedded, hostRole })
}

afterEach(() => {
  useAuthStore.setState({ user: null, isAuthenticated: false })
  resetEmbedding()
})

describe('useRole', () => {
  it('is null when nobody is signed in', () => {
    expect(renderHook(() => useRole()).result.current).toBeNull()
  })

  it('reads the role on the user payload', () => {
    signIn('operator')
    expect(renderHook(() => useRole()).result.current).toBe('operator')
  })

  it('reads an unknown payload role as viewer', () => {
    signIn('superuser')
    expect(renderHook(() => useRole()).result.current).toBe('viewer')
  })

  it('prefers the payload role over the host page role', () => {
    signIn('viewer')
    host(true, 'owner')
    expect(renderHook(() => useRole()).result.current).toBe('viewer')
  })

  it('uses the host page role when embedded and the payload has none', () => {
    signIn(undefined)
    host(true, 'operator')
    expect(renderHook(() => useRole()).result.current).toBe('operator')
  })

  it('ignores the host page role when not embedded', () => {
    signIn(null)
    host(false, 'owner')
    expect(renderHook(() => useRole()).result.current).toBeNull()
  })

  it('follows a change to the store', () => {
    signIn('viewer')
    const { result, rerender } = renderHook(() => useRole())
    expect(result.current).toBe('viewer')
    signIn('owner')
    rerender()
    expect(result.current).toBe('owner')
  })
})

describe('useRoleMayDo', () => {
  it('is true when no role is known', () => {
    expect(
      renderHook(() => useRoleMayDo('PUT /api/v1/gateway/settings')).result
        .current
    ).toBe(true)
  })

  it('is false for a role below the operation minimum', () => {
    signIn('viewer')
    expect(
      renderHook(() => useRoleMayDo('POST /api/v1/nodes/bulk/identify'))
        .result.current
    ).toBe(false)
  })

  it('is true for a role at the operation minimum', () => {
    signIn('operator')
    expect(
      renderHook(() => useRoleMayDo('POST /api/v1/nodes/bulk/identify'))
        .result.current
    ).toBe(true)
  })
})

describe('useRoleRestriction', () => {
  it('is null when allowed', () => {
    signIn('owner')
    expect(
      renderHook(() => useRoleRestriction('PUT /api/v1/gateway/settings'))
        .result.current
    ).toBeNull()
  })

  it('gives the refusal sentence when refused', () => {
    signIn('operator')
    expect(
      renderHook(() => useRoleRestriction('PUT /api/v1/gateway/settings'))
        .result.current
    ).toBe('This needs the owner role. You are signed in as operator.')
  })
})

describe('useIsViewOnly', () => {
  it('is true for a viewer', () => {
    signIn('viewer')
    expect(renderHook(() => useIsViewOnly()).result.current).toBe(true)
  })

  it('is true for a viewer the host page reports, with no payload role', () => {
    host(true, 'viewer')
    expect(renderHook(() => useIsViewOnly()).result.current).toBe(true)
  })

  it.each(['operator', 'owner'] as const)('is false for %s', role => {
    signIn(role)
    expect(renderHook(() => useIsViewOnly()).result.current).toBe(false)
  })

  it('is false when no role is known', () => {
    expect(renderHook(() => useIsViewOnly()).result.current).toBe(false)
  })
})
