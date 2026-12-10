// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'

import {
  gatewayTurnsOffKeys,
  isInvited,
  isOnlyOwner,
  lastOwnerAlert,
  removeWords,
  roleChangeLeavesNoOwner,
  rowActions,
  TURN_OFF_KEY_OPERATION,
  turnOffKeyWords,
} from './users.rules'

const KEY = {
  actingRole: 'operator',
  cap: 'operator',
  createdAt: null,
  expiresAt: null,
  lastUsed: null,
  state: 'active',
} as const

const alex = { username: 'alex.morgan', displayName: 'Alex Morgan', role: 'owner', agentKey: KEY } as const
const jamie = { username: 'jamie.chen', displayName: 'Jamie Chen', role: 'operator', agentKey: KEY } as const
const maria = { username: 'maria.lopez', displayName: 'Maria Lopez', role: 'operator', agentKey: null } as const

describe('the only owner', () => {
  it('is the one owner among people of lower roles', () => {
    expect(isOnlyOwner([alex, jamie, maria], 'alex.morgan')).toBe(true)
    expect(isOnlyOwner([alex, jamie, maria], 'jamie.chen')).toBe(false)
  })

  it('is no one once a second owner exists', () => {
    const two = [alex, { ...jamie, role: 'owner' as const }]
    expect(isOnlyOwner(two, 'alex.morgan')).toBe(false)
    expect(roleChangeLeavesNoOwner(two, 'alex.morgan', 'viewer')).toBe(false)
  })

  it('may not step down to operator or viewer, and may stay owner', () => {
    const people = [alex, jamie]
    expect(roleChangeLeavesNoOwner(people, 'alex.morgan', 'operator')).toBe(true)
    expect(roleChangeLeavesNoOwner(people, 'alex.morgan', 'viewer')).toBe(true)
    expect(roleChangeLeavesNoOwner(people, 'alex.morgan', 'owner')).toBe(false)
  })

  it('is not decided by name: a lone owner who is not the one changed blocks nothing', () => {
    expect(roleChangeLeavesNoOwner([alex, jamie], 'jamie.chen', 'viewer')).toBe(false)
  })

  it('is worded as the gateway words its refusal', () => {
    expect(lastOwnerAlert(alex)).toEqual({
      title: 'Alex Morgan is the only owner',
      body: 'Make someone else an owner first, so this gateway always has one.',
    })
  })
})

describe("a row's actions", () => {
  it('offers all four for another person holding a key', () => {
    expect(rowActions(jamie, 'alex.morgan', true)).toEqual(['change-role', 'reset-password', 'turn-off-key', 'remove'])
  })

  it('never offers Reset password on your own row', () => {
    expect(rowActions(alex, 'alex.morgan', true)).toEqual(['change-role', 'turn-off-key', 'remove'])
  })

  it('offers Turn off agent key only for a person with a key', () => {
    expect(rowActions(maria, 'alex.morgan', true)).toEqual(['change-role', 'reset-password', 'remove'])
  })

  it('offers Turn off agent key only when the gateway serves the operation', () => {
    expect(rowActions(jamie, 'alex.morgan', false)).not.toContain('turn-off-key')
    expect(gatewayTurnsOffKeys({})).toBe(false)
    expect(gatewayTurnsOffKeys({ [TURN_OFF_KEY_OPERATION]: 'owner' })).toBe(true)
  })

  it('treats no signed-in name as nobody\'s own row', () => {
    expect(rowActions(alex, null, true)).toContain('reset-password')
  })
})

describe('an invitation', () => {
  it('is a person with no password and an invite code', () => {
    expect(isInvited({ passwordSet: false, pendingCode: { purpose: 'invite', expiresAt: null } })).toBe(true)
  })

  it('is not a reset in progress, nor a person with a password', () => {
    expect(isInvited({ passwordSet: false, pendingCode: { purpose: 'reset', expiresAt: null } })).toBe(false)
    expect(isInvited({ passwordSet: true, pendingCode: null })).toBe(false)
  })
})

describe('the confirms', () => {
  it('name the person being removed', () => {
    expect(removeWords(jamie, 'alex.morgan').body).toBe(
      'Remove Jamie Chen? They can no longer sign in, and their agent key stops.'
    )
  })

  it('say what removing yourself does', () => {
    expect(removeWords(alex, 'alex.morgan').body).toBe(
      'Remove yourself? You will be signed out and can no longer sign in.'
    )
  })

  it('name whose key is turned off', () => {
    expect(turnOffKeyWords(jamie).body).toMatch(/^Turn off Jamie Chen's agent key\?/)
  })
})
