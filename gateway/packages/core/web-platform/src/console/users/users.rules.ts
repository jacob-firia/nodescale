// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The Users page's rules, apart from its components: who is the gateway's
 * only owner, which actions a person's row offers, and how the page words a
 * last use and each confirm. The gateway enforces every one of these again
 * (a 409 for the last owner and for a change to a newer record); the page
 * applies them first so an owner is never offered a change that will be
 * refused.
 */
import type { Person } from '../../shared/api/generated/types.gen'
import { ROUTE_ROLES } from '../../shared/api/generated/route-roles.gen'

export { lastUsedLabel } from '../../shared/ui/key-status'

export type PersonRole = Person['role']

export const ROLE_LABEL: Record<PersonRole, string> = {
  viewer: 'Viewer',
  operator: 'Operator',
  owner: 'Owner',
}

/** What each role may do, under its choice in Add user. */
export const ROLE_HELP: Record<PersonRole, string> = {
  viewer: 'Can look. Cannot change anything.',
  operator: 'Can change settings and run commands.',
  owner: 'Can also manage users and agent keys.',
}

/** The role choices' order, lowest role first. */
export const ROLE_ORDER: readonly PersonRole[] = ['viewer', 'operator', 'owner']

export type RowActionId =
  | 'change-role'
  | 'reset-password'
  | 'turn-off-key'
  | 'remove'

export const ROW_ACTION_LABEL: Record<RowActionId, string> = {
  'change-role': 'Change role',
  'reset-password': 'Reset password',
  'turn-off-key': 'Turn off agent key',
  remove: 'Remove',
}

/** The operation an owner turns off someone else's agent key with. */
export const TURN_OFF_KEY_OPERATION = 'DELETE /api/v1/users/{username}/agent-key'

/**
 * Whether this gateway serves the operation that turns off someone's key.
 * The menu never offers an action the gateway would answer with a 404.
 */
export function gatewayTurnsOffKeys(
  roles: Readonly<Record<string, string>> = ROUTE_ROLES
): boolean {
  return TURN_OFF_KEY_OPERATION in roles
}

/** True when `username` is an owner and no one else is. */
export function isOnlyOwner(
  people: readonly Pick<Person, 'username' | 'role'>[],
  username: string
): boolean {
  const owners = people.filter(p => p.role === 'owner')
  return owners.length === 1 && owners[0]?.username === username
}

/** True when the change would leave the gateway with no owner. */
export function roleChangeLeavesNoOwner(
  people: readonly Pick<Person, 'username' | 'role'>[],
  username: string,
  nextRole: PersonRole
): boolean {
  return nextRole !== 'owner' && isOnlyOwner(people, username)
}

/** True while the person has an invitation code they have not used. */
export function isInvited(
  person: Pick<Person, 'passwordSet' | 'pendingCode'>
): boolean {
  return !person.passwordSet && person.pendingCode?.purpose === 'invite'
}

/**
 * The actions a person's row offers, in menu order. An owner does not reset
 * their own password here (the account menu changes it); turning off a key
 * is offered only for a person who has one, and only when the gateway can.
 */
export function rowActions(
  person: Pick<Person, 'username' | 'agentKey'>,
  me: string | null,
  turnOffKeys: boolean = gatewayTurnsOffKeys()
): RowActionId[] {
  const own = me !== null && person.username === me
  const actions: RowActionId[] = ['change-role']
  if (!own) actions.push('reset-password')
  if (person.agentKey && turnOffKeys) actions.push('turn-off-key')
  actions.push('remove')
  return actions
}

export interface ConfirmWords {
  readonly title: string
  readonly body: string
  readonly confirm: string
}

/** The Remove confirm: naming the person, or saying what removing yourself does. */
export function removeWords(
  person: Pick<Person, 'username' | 'displayName'>,
  me: string | null
): ConfirmWords {
  if (me !== null && person.username === me) {
    return {
      title: 'Remove yourself',
      body: 'Remove yourself? You will be signed out and can no longer sign in.',
      confirm: 'Remove',
    }
  }
  return {
    title: `Remove ${person.displayName}`,
    body: `Remove ${person.displayName}? They can no longer sign in, and their agent key stops.`,
    confirm: 'Remove',
  }
}

/** The Turn off agent key confirm. */
export function turnOffKeyWords(
  person: Pick<Person, 'displayName'>
): ConfirmWords {
  return {
    title: 'Turn off agent key',
    body: `Turn off ${person.displayName}'s agent key? Their assistant stops working with this gateway at once. They can make a new key.`,
    confirm: 'Turn off',
  }
}

/** The Reset password confirm; the code it makes is shown in the next dialog. */
export function resetWords(person: Pick<Person, 'displayName'>): ConfirmWords {
  return {
    title: `Reset password for ${person.displayName}`,
    body: `Reset ${person.displayName}'s password? Their password stops working and they are signed out; their agent key keeps working. You give them a one-time code to choose a new password.`,
    confirm: 'Reset',
  }
}

/** The alert for a change that would leave no owner, as the gateway words its 409. */
export function lastOwnerAlert(person: Pick<Person, 'displayName'>): {
  readonly title: string
  readonly body: string
} {
  return {
    title: `${person.displayName} is the only owner`,
    body: 'Make someone else an owner first, so this gateway always has one.',
  }
}
