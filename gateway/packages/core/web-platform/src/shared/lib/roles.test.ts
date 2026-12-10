// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it, vi } from 'vitest'
import {
  minimumRole,
  parseRole,
  resolveRole,
  roleAtLeast,
  roleFromUser,
  roleMayDo,
  roleRefusalText,
  roleRestriction,
} from './roles'

vi.mock('../api/generated/route-roles.gen', () => ({
  ROUTE_ROLES: {
    'GET /api/v1/nodes': 'viewer',
    'POST /api/v1/nodes/bulk/identify': 'operator',
    'PUT /api/v1/gateway/settings': 'owner',
  },
}))

describe('parseRole', () => {
  it.each(['viewer', 'operator', 'owner'] as const)('accepts %s', role => {
    expect(parseRole(role)).toBe(role)
  })

  it.each([undefined, null, '', 'admin', 'Owner', 3, {}])(
    'rejects %p',
    value => {
      expect(parseRole(value)).toBeNull()
    }
  )
})

describe('roleAtLeast', () => {
  it('orders viewer < operator < owner', () => {
    expect(roleAtLeast('viewer', 'viewer')).toBe(true)
    expect(roleAtLeast('viewer', 'operator')).toBe(false)
    expect(roleAtLeast('viewer', 'owner')).toBe(false)
    expect(roleAtLeast('operator', 'viewer')).toBe(true)
    expect(roleAtLeast('operator', 'operator')).toBe(true)
    expect(roleAtLeast('operator', 'owner')).toBe(false)
    expect(roleAtLeast('owner', 'viewer')).toBe(true)
    expect(roleAtLeast('owner', 'operator')).toBe(true)
    expect(roleAtLeast('owner', 'owner')).toBe(true)
  })
})

describe('minimumRole', () => {
  it('reads the generated table', () => {
    expect(minimumRole('GET /api/v1/nodes')).toBe('viewer')
    expect(minimumRole('POST /api/v1/nodes/bulk/identify')).toBe('operator')
    expect(minimumRole('PUT /api/v1/gateway/settings')).toBe('owner')
  })

  it('treats an operation the table does not know as owner-only', () => {
    expect(minimumRole('DELETE /api/v1/unknown')).toBe('owner')
  })
})

describe('roleMayDo', () => {
  it('answers true when no role is known', () => {
    expect(roleMayDo(null, 'PUT /api/v1/gateway/settings')).toBe(true)
    expect(roleMayDo(null, 'DELETE /api/v1/unknown')).toBe(true)
  })

  it('compares the role with the operation minimum', () => {
    expect(roleMayDo('viewer', 'GET /api/v1/nodes')).toBe(true)
    expect(roleMayDo('viewer', 'POST /api/v1/nodes/bulk/identify')).toBe(
      false
    )
    expect(roleMayDo('operator', 'POST /api/v1/nodes/bulk/identify')).toBe(
      true
    )
    expect(roleMayDo('operator', 'PUT /api/v1/gateway/settings')).toBe(false)
    expect(roleMayDo('owner', 'PUT /api/v1/gateway/settings')).toBe(true)
    expect(roleMayDo('operator', 'DELETE /api/v1/unknown')).toBe(false)
    expect(roleMayDo('owner', 'DELETE /api/v1/unknown')).toBe(true)
  })
})

describe('roleRefusalText', () => {
  it('words a below-owner requirement as "or higher"', () => {
    expect(roleRefusalText('viewer', 'operator')).toBe(
      'This needs the operator role or higher. You are signed in as viewer.'
    )
  })

  it('words an owner requirement without "or higher"', () => {
    expect(roleRefusalText('operator', 'owner')).toBe(
      'This needs the owner role. You are signed in as operator.'
    )
  })
})

describe('roleRestriction', () => {
  it('is null when the role may do the operation', () => {
    expect(roleRestriction('viewer', 'GET /api/v1/nodes')).toBeNull()
    expect(
      roleRestriction('operator', 'POST /api/v1/nodes/bulk/identify')
    ).toBeNull()
    expect(roleRestriction('owner', 'PUT /api/v1/gateway/settings')).toBeNull()
  })

  it('is null when no role is known', () => {
    expect(roleRestriction(null, 'PUT /api/v1/gateway/settings')).toBeNull()
  })

  it('gives the refusal sentence when the role is too low', () => {
    expect(
      roleRestriction('viewer', 'POST /api/v1/nodes/bulk/identify')
    ).toBe(
      'This needs the operator role or higher. You are signed in as viewer.'
    )
    expect(roleRestriction('operator', 'PUT /api/v1/gateway/settings')).toBe(
      'This needs the owner role. You are signed in as operator.'
    )
    expect(roleRestriction('viewer', 'DELETE /api/v1/unknown')).toBe(
      'This needs the owner role. You are signed in as viewer.'
    )
  })
})

describe('roleFromUser', () => {
  it('is null for no user or a non-object', () => {
    expect(roleFromUser(null)).toBeNull()
    expect(roleFromUser(undefined)).toBeNull()
    expect(roleFromUser('owner')).toBeNull()
  })

  it('is null when the payload carries no role', () => {
    expect(roleFromUser({ username: 'a' })).toBeNull()
    expect(roleFromUser({ username: 'a', role: undefined })).toBeNull()
    expect(roleFromUser({ username: 'a', role: null })).toBeNull()
  })

  it('reads an unknown role as viewer (fail closed)', () => {
    expect(roleFromUser({ role: 'admin' })).toBe('viewer')
    expect(roleFromUser({ role: 42 })).toBe('viewer')
    expect(roleFromUser({ role: '' })).toBe('viewer')
  })

  it.each(['viewer', 'operator', 'owner'] as const)(
    'returns a valid role %s as itself',
    role => {
      expect(roleFromUser({ role })).toBe(role)
    }
  )
})

describe('resolveRole', () => {
  it('prefers the payload role over the host page role', () => {
    expect(
      resolveRole({ role: 'viewer' }, { embedded: true, hostRole: 'owner' })
    ).toBe('viewer')
  })

  it('uses the host page role when the payload has none, when embedded', () => {
    expect(
      resolveRole({ username: 'a' }, { embedded: true, hostRole: 'operator' })
    ).toBe('operator')
    expect(
      resolveRole(null, { embedded: true, hostRole: 'viewer' })
    ).toBe('viewer')
  })

  it('ignores the host page role when not embedded', () => {
    expect(
      resolveRole({ username: 'a' }, { embedded: false, hostRole: 'owner' })
    ).toBeNull()
  })

  it('is null when nothing is known', () => {
    expect(
      resolveRole(null, { embedded: true, hostRole: null })
    ).toBeNull()
    expect(
      resolveRole(null, { embedded: false, hostRole: null })
    ).toBeNull()
  })
})
