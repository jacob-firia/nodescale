// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * API Error Classes
 *
 * Custom error types for API layer:
 * - ApiError: Wraps RFC 9457 ProblemDetail for HTTP errors
 * - ValidationError: Captures Zod issues when API response doesn't match schema
 */

import type { ZodError } from 'zod'
import type { Role } from './roles'

/** A role name from a problem body; anything else is not a role. */
function asRole(value: unknown): Role | null {
  return value === 'viewer' || value === 'operator' || value === 'owner'
    ? value
    : null
}

/** One field the server rejected, from a 422's `errors` list. */
export interface ProblemFieldError {
  /** Dotted path, e.g. `body.alarmThresholds.alarms.3.thresholdTrip`. */
  readonly field: string
  readonly message: string
  readonly type?: string
  /** The limit the value went over, when the server names one. */
  readonly limit?: number
  /** The unit of `limit`, always Celsius-based (`°C`, `°C/min`). */
  readonly unit?: string
}

/** RFC 9457 Problem Detail structure (camelCase frontend version) */
export interface ProblemDetail {
  type: string
  title: string
  status: number
  detail: string
  requestId: string
  instance?: string
  errors?: readonly ProblemFieldError[]
  /** RFC 9457 extension members: facts specific to this problem. */
  extensions?: Readonly<Record<string, unknown>>
}

/**
 * Error thrown when the API returns an HTTP error response.
 * Wraps RFC 9457 ProblemDetail structure.
 */
export class ApiError extends Error {
  readonly type: string
  readonly title: string
  readonly status: number
  readonly detail: string
  readonly requestId: string
  readonly instance?: string
  /** Per-field validation errors, when the server sent them (422). */
  readonly errors?: readonly ProblemFieldError[]
  /**
   * RFC 9457 extension members the server added for this problem — for a
   * version conflict, who saved since and when. Empty when there are none.
   */
  readonly extensions: Readonly<Record<string, unknown>>

  constructor(problem: ProblemDetail) {
    super(problem.detail)
    this.name = 'ApiError'
    this.type = problem.type
    this.title = problem.title
    this.status = problem.status
    this.detail = problem.detail
    this.requestId = problem.requestId
    this.instance = problem.instance
    this.errors = problem.errors
    this.extensions = problem.extensions ?? {}
  }

  /** Check if this is a specific HTTP status code */
  isStatus(status: number): boolean {
    return this.status === status
  }

  /** Check if this is a 404 Not Found error */
  isNotFound(): boolean {
    return this.status === 404
  }

  /** Check if this is a 401 Unauthorized error */
  isUnauthorized(): boolean {
    return this.status === 401
  }

  /** Check if this is a 403 Forbidden error */
  isForbidden(): boolean {
    return this.status === 403
  }

  /**
   * The signed-in role a 403 names (`role`), when the refusal was about role.
   * Null for any other error. The 403 body is an RFC 9457 problem with two
   * extra fields, `role` and `required_role`.
   */
  get role(): Role | null {
    return this.status === 403 ? asRole(this.extensions['role']) : null
  }

  /**
   * The role the refused operation needs (`required_role`), when the refusal
   * was about role. Null for any other error. A proxy in front of the gateway
   * that does not know routes says `operator`; the gateway names the route's
   * declared role.
   */
  get requiredRole(): Role | null {
    if (this.status !== 403) return null
    return asRole(
      this.extensions['required_role'] ?? this.extensions['requiredRole']
    )
  }

  /** A 403 that names the role it needed: the user's role is too low. */
  isRoleRefusal(): boolean {
    return this.requiredRole !== null
  }

  /** Check if this is a validation error (400 or 422) */
  isValidationError(): boolean {
    return this.status === 400 || this.status === 422
  }
}

/**
 * Error thrown when the API response doesn't match the expected Zod schema.
 * This indicates a contract mismatch between frontend and backend.
 */
export class ValidationError extends Error {
  readonly issues: ZodError['issues']
  readonly requestId?: string

  constructor(zodError: ZodError, requestId?: string) {
    const message = `API response validation failed: ${zodError.issues.length} issue(s)`
    super(message)
    this.name = 'ValidationError'
    this.issues = zodError.issues
    this.requestId = requestId
  }

  /**
   * Get a formatted summary of validation issues.
   *
   * Pass `maxIssues` where the summary is rendered rather than logged. A
   * contract mismatch is rarely one field: a backend that is behind the
   * frontend by a whole schema fails every field under it at once, and a
   * thirty-line summary in an alert is read as noise. Naming the first few
   * and counting the rest still identifies which surface drifted.
   */
  getSummary(maxIssues?: number): string {
    const lines = this.issues.map(
      issue => `${issue.path.join('.')}: ${issue.message}`
    )
    if (maxIssues === undefined || lines.length <= maxIssues) {
      return lines.join('; ')
    }
    return `${lines.slice(0, maxIssues).join('; ')}; and ${lines.length - maxIssues} more`
  }
}

/** A server validation message addressed to one form field. */
export interface FormFieldError {
  /** A react-hook-form path (`alarmThresholds.alarms.3.thresholdTrip`), or `root`. */
  readonly name: string
  readonly message: string
  /** The server's machine-readable reason, when it sent one. */
  readonly type?: string
  /** The limit the value went over, so the form can say what to type. */
  readonly limit?: number
  /** The unit of `limit`, always Celsius-based. */
  readonly unit?: string
}

/** Where a 422 says a rejected field lives in the request body. */
const BODY_PREFIX = 'body.'

/**
 * Map a server 422's per-field errors onto form fields, for `setError`.
 *
 * The server names each field by its location and camelCase JSON path
 * (`body.alarmThresholds.alarms.3.thresholdTrip`); a form built on the same
 * request shape uses that path without the `body.` prefix, list indexes
 * included. An error about the whole body, or about the URL rather than the
 * body, has no input to sit on and goes to `root`. The server's reason code
 * and any limit it names come along, so a form can reword the message in
 * the site's own unit. Only the first message
 * per field is kept, since an input shows one. Anything that is not an
 * ApiError with field errors maps to nothing.
 */
export function toFormFieldErrors(error: unknown): readonly FormFieldError[] {
  if (!(error instanceof ApiError) || !error.errors) return []
  const seen = new Set<string>()
  const out: FormFieldError[] = []
  for (const { field, message, type, limit, unit } of error.errors) {
    const name = field.startsWith(BODY_PREFIX)
      ? field.slice(BODY_PREFIX.length)
      : 'root'
    if (seen.has(name)) continue
    seen.add(name)
    out.push({
      name,
      message,
      ...(type !== undefined && { type }),
      ...(limit !== undefined && { limit }),
      ...(unit !== undefined && { unit }),
    })
  }
  return out
}

/**
 * The facts of a role refusal (a 403 naming `required_role`), or null for any
 * other error. `detail` is the server's own sentence, which is what a screen
 * shows: never a generic "something went wrong".
 */
export interface RoleRefusal {
  readonly role: Role | null
  readonly requiredRole: Role
  readonly detail: string
}

export function toRoleRefusal(error: unknown): RoleRefusal | null {
  if (!(error instanceof ApiError)) return null
  const requiredRole = error.requiredRole
  if (requiredRole === null) return null
  return { role: error.role, requiredRole, detail: error.detail }
}
