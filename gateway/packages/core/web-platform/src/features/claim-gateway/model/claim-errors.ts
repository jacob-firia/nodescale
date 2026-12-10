// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * What to tell the person claiming a gateway when the gateway refuses.
 *
 * Each console has its own API client and error class, so this reads only the
 * HTTP status and the problem's detail, which both carry.
 */

interface ProblemLike {
  readonly status?: unknown
  readonly detail?: unknown
}

/**
 * A refusal as the form shows it: a title naming what went wrong, a line saying
 * what to do, and, when one field is at fault, the short error under that field.
 */
export interface ClaimError {
  readonly title: string
  readonly line: string
  /** Under the code field, when the code was the problem. */
  readonly codeError?: string
}

/**
 * What the gateway's refusal means for the person claiming it. `codeName` is
 * what the form calls its code: "setup code", or "recovery code".
 */
export function claimError(
  error: unknown,
  codeName = 'setup code'
): ClaimError {
  const problem = (error ?? {}) as ProblemLike
  const detail =
    typeof problem.detail === 'string' && problem.detail !== ''
      ? problem.detail
      : null
  switch (problem.status) {
    case 401:
      return {
        title: `That ${codeName} is not right`,
        line: 'Check the code and try again.',
        codeError: `Wrong ${codeName}`,
      }
    case 409:
      return {
        title: 'This gateway already has an owner',
        line: 'Sign in instead.',
      }
    case 422:
      return {
        title: 'The gateway refused that owner',
        line: detail ?? 'Check the username and password.',
      }
    case 429:
      return {
        title: `Too many wrong ${codeName}s`,
        line: 'Wait a minute and try again.',
      }
    default:
      return { title: 'The gateway did not answer', line: 'Try again.' }
  }
}

/** The setup code as the gateway stores it: no spaces or dashes, upper case. */
export function normalizeSetupCode(text: string): string {
  return text.replace(/[\s-]/g, '').toUpperCase()
}

/** The shortest password the gateway accepts for an owner. */
export const MIN_OWNER_PASSWORD_LENGTH = 8
