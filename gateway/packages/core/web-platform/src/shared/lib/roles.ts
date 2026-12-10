// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Who may do what on a gateway: owner > operator > viewer.
 *
 * The gateway refuses an operation from a role below the one its OpenAPI document marks
 * (`x-min-role`). `ROUTE_ROLES` is generated from those marks, so a screen offers a control
 * only to a role the gateway would let through. The gateway still refuses on its own.
 *
 * Screens call `useRoleMayDo` (or `useCan`) with an exact `METHOD /path` key.
 */

import { useAuthStore } from '../../app/stores/auth-store'
import { useEmbeddingStore } from '../../app/stores/embedding-store'
import { ROUTE_ROLES, type RouteOperation } from '../api/generated/route-roles.gen'

/** An operation the generated table lists, checked when the code compiles. */
export type { RouteOperation }

export type Role = 'viewer' | 'operator' | 'owner'

/** `METHOD /path`, exactly as the gateway's OpenAPI document writes the route. */
export type RoleOperation =
  `${'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'} /${string}`

/** Least to most: each role can do everything the one before it can. */
export const ROLE_ORDER: readonly Role[] = ['viewer', 'operator', 'owner']

/** Each role as a person reads it. */
export const ROLE_LABELS: Readonly<Record<Role, string>> = {
  viewer: 'Viewer',
  operator: 'Operator',
  owner: 'Owner',
}

export function parseRole(value: unknown): Role | null {
  return value === 'viewer' || value === 'operator' || value === 'owner'
    ? value
    : null
}

/** Whether `role` is `minimum` or higher. */
export function roleAtLeast(role: Role, minimum: Role): boolean {
  return ROLE_ORDER.indexOf(role) >= ROLE_ORDER.indexOf(minimum)
}

/**
 * The lowest role the gateway lets do `operation`. An operation the table does not know is
 * treated as owner-only here (the gateway's deny-by-default refuses an undeclared route).
 */
export function minimumRole(operation: RoleOperation): Role {
  return (
    registeredRouteRoles[operation] ??
    (ROUTE_ROLES as Readonly<Record<string, Role>>)[operation] ??
    'owner'
  )
}

const registeredRouteRoles: Record<string, Role> = {}

/**
 * Add an app's own route roles to the table this package was generated with. The package's
 * table comes from the reference app's OpenAPI snapshot, so routes a product adds would read
 * as owner-only; the product generates its own table (`scripts/route-roles.mjs --spec
 * <its snapshot> --out <file> --role-import @iot/web-platform/shared/lib/roles`) and registers
 * it once, before the first render. A registered row wins over the package's own.
 */
export function registerRouteRoles(rows: Readonly<Record<string, Role>>): void {
  Object.assign(registeredRouteRoles, rows)
}

/**
 * Whether `role` may do `operation`. No role known (not signed in yet, or a gateway too old
 * to send one) answers true: screens sit behind sign-in, and the gateway still refuses.
 */
export function roleMayDo(
  role: Role | null,
  operation: RoleOperation
): boolean {
  return role === null || roleAtLeast(role, minimumRole(operation))
}

/**
 * The sentence a refusal shows, worded as the gateway's 403 `detail`:
 * "This needs the operator role or higher. You are signed in as viewer."
 */
export function roleRefusalText(role: Role, required: Role): string {
  const needs =
    required === 'owner'
      ? 'This needs the owner role.'
      : `This needs the ${required} role or higher.`
  return `${needs} You are signed in as ${role}.`
}

/**
 * Why `role` may not do `operation`, as a sentence for a tooltip or notice; null when it may
 * (or when no role is known, as in `roleMayDo`).
 */
export function roleRestriction(
  role: Role | null,
  operation: RoleOperation
): string | null {
  if (roleMayDo(role, operation) || role === null) return null
  return roleRefusalText(role, minimumRole(operation))
}

/**
 * The role the gateway gave in a user payload (`/auth/me`, login, assert). Absent means a
 * gateway too old to send one (null). Present but not one of the three reads as `viewer`:
 * fail closed, as the gateway does with an unknown role header.
 */
export function roleFromUser(user: unknown): Role | null {
  if (user === null || typeof user !== 'object' || !('role' in user)) {
    return null
  }
  const raw = (user as { role?: unknown }).role
  if (raw === undefined || raw === null) return null
  return parseRole(raw) ?? 'viewer'
}

/**
 * Pure form of `useRole`: the user payload's role wins; in a host page that frames the
 * console, the role the host reported (`setHostRole`) stands in until the payload carries
 * one; otherwise null.
 */
export function resolveRole(
  user: unknown,
  host: { embedded: boolean; hostRole: Role | null }
): Role | null {
  return roleFromUser(user) ?? (host.embedded ? host.hostRole : null)
}

/** The signed-in user's role (see `resolveRole`), or null when none is known. */
export function useRole(): Role | null {
  const fromUser = useAuthStore(state => roleFromUser(state.user))
  const hostRole = useEmbeddingStore(state =>
    state.embedded ? state.hostRole : null
  )
  return fromUser ?? hostRole
}

/** Hook form of `roleMayDo` for the signed-in user. */
export function useRoleMayDo(operation: RoleOperation): boolean {
  return roleMayDo(useRole(), operation)
}

/** Hook form of `roleRestriction`: null when allowed, else the reason to show. */
export function useRoleRestriction(operation: RoleOperation): string | null {
  return roleRestriction(useRole(), operation)
}

/** True when the signed-in user is known to be a viewer: screens show "View only" once. */
export function useIsViewOnly(): boolean {
  return useRole() === 'viewer'
}

/** What a request the role was refused says, before the gateway's own words. */
export const ROLE_REFUSAL = "Your role can't do this."

/** The problem type of the gateway's refusal of a role below an operation's. */
export const ROLE_REFUSAL_TYPE = 'urn:problem-type:forbidden'

/**
 * The detail a refused request shows: the plain sentence first, then the
 * gateway's own words (which name the role needed). Other refusals with a 403,
 * such as a feature switched off, keep their words unchanged.
 */
export function withRefusalDetail<P extends { type: string; detail: string }>(
  problem: P
): P {
  return problem.type === ROLE_REFUSAL_TYPE
    ? { ...problem, detail: `${ROLE_REFUSAL} ${problem.detail}` }
    : problem
}
