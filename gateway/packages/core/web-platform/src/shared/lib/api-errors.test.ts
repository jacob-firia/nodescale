// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from 'vitest'
import { z } from 'zod'
import {
  ApiError,
  ValidationError,
  toFormFieldErrors,
  toRoleRefusal,
} from './api-errors'
import { ProblemDetailSchema } from './common.schema'
import type { ProblemDetail } from './api-errors'

// ============================================================================
// Helpers
// ============================================================================

function makeProblem(overrides: Partial<ProblemDetail> = {}): ProblemDetail {
  return {
    type: 'https://example.com/errors/test',
    title: 'Test Error',
    status: 500,
    detail: 'Something went wrong',
    requestId: 'req-abc-123',
    ...overrides,
  }
}

/** Produce a real ZodError by intentionally failing a schema parse. */
function makeZodError(schema: z.ZodTypeAny, value: unknown): z.ZodError {
  const result = schema.safeParse(value)
  if (result.success) throw new Error('Expected parse failure but it succeeded')
  return result.error
}

// ============================================================================
// ApiError
// ============================================================================

describe('ApiError', () => {
  describe('construction', () => {
    it('sets name to "ApiError"', () => {
      const err = new ApiError(makeProblem())
      expect(err.name).toBe('ApiError')
    })

    it('sets message to the detail field', () => {
      const err = new ApiError(makeProblem({ detail: 'Node not found' }))
      expect(err.message).toBe('Node not found')
    })

    it('copies all ProblemDetail fields', () => {
      const problem = makeProblem({
        type: 'https://example.com/not-found',
        title: 'Not Found',
        status: 404,
        detail: 'Device 42 does not exist',
        requestId: 'req-xyz-999',
        instance: '/devices/42',
      })
      const err = new ApiError(problem)
      expect(err.type).toBe(problem.type)
      expect(err.title).toBe(problem.title)
      expect(err.status).toBe(problem.status)
      expect(err.detail).toBe(problem.detail)
      expect(err.requestId).toBe(problem.requestId)
      expect(err.instance).toBe(problem.instance)
    })

    it('instance is undefined when omitted from problem', () => {
      const err = new ApiError(makeProblem())
      expect(err.instance).toBeUndefined()
    })

    it('is an instance of Error', () => {
      expect(new ApiError(makeProblem())).toBeInstanceOf(Error)
    })
  })

  describe('isStatus()', () => {
    it('returns true when the status matches', () => {
      const err = new ApiError(makeProblem({ status: 422 }))
      expect(err.isStatus(422)).toBe(true)
    })

    it('returns false when the status does not match', () => {
      const err = new ApiError(makeProblem({ status: 422 }))
      expect(err.isStatus(500)).toBe(false)
    })
  })

  describe('isNotFound()', () => {
    it('returns true for 404', () => {
      expect(new ApiError(makeProblem({ status: 404 })).isNotFound()).toBe(true)
    })

    it('returns false for non-404 statuses', () => {
      expect(new ApiError(makeProblem({ status: 200 })).isNotFound()).toBe(
        false
      )
      expect(new ApiError(makeProblem({ status: 500 })).isNotFound()).toBe(
        false
      )
    })
  })

  describe('isUnauthorized()', () => {
    it('returns true for 401', () => {
      expect(new ApiError(makeProblem({ status: 401 })).isUnauthorized()).toBe(
        true
      )
    })

    it('returns false for other statuses', () => {
      expect(new ApiError(makeProblem({ status: 403 })).isUnauthorized()).toBe(
        false
      )
    })
  })

  describe('isForbidden()', () => {
    it('returns true for 403', () => {
      expect(new ApiError(makeProblem({ status: 403 })).isForbidden()).toBe(
        true
      )
    })

    it('returns false for other statuses', () => {
      expect(new ApiError(makeProblem({ status: 401 })).isForbidden()).toBe(
        false
      )
    })
  })

  describe('isValidationError()', () => {
    it('returns true for 400', () => {
      expect(
        new ApiError(makeProblem({ status: 400 })).isValidationError()
      ).toBe(true)
    })

    it('returns true for 422', () => {
      expect(
        new ApiError(makeProblem({ status: 422 })).isValidationError()
      ).toBe(true)
    })

    it('returns false for other statuses', () => {
      expect(
        new ApiError(makeProblem({ status: 404 })).isValidationError()
      ).toBe(false)
      expect(
        new ApiError(makeProblem({ status: 500 })).isValidationError()
      ).toBe(false)
    })
  })
})

// ============================================================================
// ValidationError
// ============================================================================

describe('ValidationError', () => {
  describe('construction', () => {
    it('sets name to "ValidationError"', () => {
      const zodErr = makeZodError(z.string(), 42)
      expect(new ValidationError(zodErr).name).toBe('ValidationError')
    })

    it('message includes the issue count', () => {
      const zodErr = makeZodError(z.object({ a: z.string(), b: z.number() }), {
        a: 1,
        b: 'x',
      })
      const err = new ValidationError(zodErr)
      expect(err.message).toContain('2 issue(s)')
    })

    it('stores zod issues on the error', () => {
      const zodErr = makeZodError(z.string(), 99)
      const err = new ValidationError(zodErr)
      expect(err.issues).toEqual(zodErr.issues)
      expect(err.issues.length).toBeGreaterThan(0)
    })

    it('stores requestId when provided', () => {
      const zodErr = makeZodError(z.string(), null)
      const err = new ValidationError(zodErr, 'req-111')
      expect(err.requestId).toBe('req-111')
    })

    it('requestId is undefined when omitted', () => {
      const zodErr = makeZodError(z.string(), null)
      expect(new ValidationError(zodErr).requestId).toBeUndefined()
    })

    it('is an instance of Error', () => {
      const zodErr = makeZodError(z.string(), null)
      expect(new ValidationError(zodErr)).toBeInstanceOf(Error)
    })
  })

  describe('getSummary()', () => {
    it('returns a semicolon-separated list of path:message pairs', () => {
      const schema = z.object({ voltage: z.number(), label: z.string() })
      const zodErr = makeZodError(schema, { voltage: 'bad', label: 42 })
      const summary = new ValidationError(zodErr).getSummary()
      expect(summary).toContain('voltage')
      expect(summary).toContain('label')
      expect(summary).toContain('; ')
    })

    it('formats a single issue without a trailing semicolon', () => {
      const zodErr = makeZodError(z.string(), 0)
      const summary = new ValidationError(zodErr).getSummary()
      expect(summary).not.toMatch(/;$/)
      expect(summary.length).toBeGreaterThan(0)
    })

    it('includes nested field paths', () => {
      const schema = z.object({ nested: z.object({ value: z.number() }) })
      const zodErr = makeZodError(schema, { nested: { value: 'not-a-number' } })
      const summary = new ValidationError(zodErr).getSummary()
      expect(summary).toContain('nested.value')
    })

    it('returns empty string when there are no issues', () => {
      // Construct a ZodError manually with zero issues to test getSummary boundary
      const { ZodError } = z
      const emptyZodErr = new ZodError([])
      const summary = new ValidationError(emptyZodErr).getSummary()
      expect(summary).toBe('')
    })

    it('caps the list and counts the remainder when maxIssues is given', () => {
      const schema = z.object({
        a: z.number(),
        b: z.number(),
        c: z.number(),
        d: z.number(),
      })
      const zodErr = makeZodError(schema, {})
      const summary = new ValidationError(zodErr).getSummary(2)
      expect(summary).toContain('a: ')
      expect(summary).toContain('b: ')
      expect(summary).not.toContain('c: ')
      expect(summary).toContain('and 2 more')
    })

    it('does not append a remainder when maxIssues exceeds the issue count', () => {
      const schema = z.object({ a: z.number(), b: z.number() })
      const zodErr = makeZodError(schema, {})
      const summary = new ValidationError(zodErr).getSummary(10)
      expect(summary).not.toContain('more')
      expect(summary).toBe(new ValidationError(zodErr).getSummary())
    })
  })
})

// ============================================================================
// toFormFieldErrors
// ============================================================================

/**
 * A 422 as gateway-server sends it, captured from
 * `PUT /api/v1/gateway/display-units` with `{"temperatureUnit": "K"}`, trimmed
 * to two of its errors.
 * The field paths use the camelCase JSON names under a `body.` prefix.
 */
const REAL_422 = {
  type: 'urn:problem-type:validation-error',
  title: 'Validation Error',
  status: 422,
  detail: 'Request validation failed',
  requestId: '4656c268-e821-45f9-aed2-9a0624d6329a',
  instance: '/api/v1/gateway/display-units',
  errors: [
    {
      field: 'body.temperatureUnit',
      message: "String should match pattern '^[CF]$'",
      type: 'string_pattern_mismatch',
    },
    { field: 'body.lengthUnit', message: 'Field required', type: 'missing' },
  ],
}

describe('ApiError extensions', () => {
  it('keeps the extension members the server added', () => {
    const error = new ApiError({
      ...REAL_422,
      status: 409,
      extensions: { savedBy: 'j.smith', currentVersion: 3 },
    })
    expect(error.extensions).toEqual({ savedBy: 'j.smith', currentVersion: 3 })
  })

  it('has no extensions when the server sent none', () => {
    expect(new ApiError(REAL_422).extensions).toEqual({})
  })
})

describe('toFormFieldErrors', () => {
  it('maps each server field error onto the form field of the same name', () => {
    expect(toFormFieldErrors(new ApiError(REAL_422))).toEqual([
      {
        name: 'temperatureUnit',
        message: "String should match pattern '^[CF]$'",
        type: 'string_pattern_mismatch',
      },
      { name: 'lengthUnit', message: 'Field required', type: 'missing' },
    ])
  })

  it('keeps the limit a value went over, so the form can say what to type', () => {
    const error = new ApiError({
      ...REAL_422,
      errors: [
        {
          field: 'body.limits.0.high',
          message: 'The high limit of a probe can be at most 120 °C.',
          type: 'above_hard_limit',
          limit: 120,
          unit: '°C',
        },
      ],
    })
    expect(toFormFieldErrors(error)).toEqual([
      {
        name: 'limits.0.high',
        message: 'The high limit of a probe can be at most 120 °C.',
        type: 'above_hard_limit',
        limit: 120,
        unit: '°C',
      },
    ])
  })

  it('keeps list indexes, so a rule row error lands on that row', () => {
    const error = new ApiError({
      ...REAL_422,
      errors: [
        {
          field: 'body.limits.3.high',
          message: 'Enter 120 or less.',
        },
      ],
    })
    expect(toFormFieldErrors(error)).toEqual([
      {
        name: 'limits.3.high',
        message: 'Enter 120 or less.',
      },
    ])
  })

  it('puts an error about the whole request on the form root', () => {
    const error = new ApiError({
      ...REAL_422,
      errors: [{ field: 'body', message: 'Invalid JSON' }],
    })
    expect(toFormFieldErrors(error)).toEqual([
      { name: 'root', message: 'Invalid JSON' },
    ])
  })

  it('puts an error about the URL, not the body, on the form root', () => {
    const error = new ApiError({
      ...REAL_422,
      errors: [{ field: 'path.device_id', message: 'Not a valid id' }],
    })
    expect(toFormFieldErrors(error)).toEqual([
      { name: 'root', message: 'Not a valid id' },
    ])
  })

  it('keeps the first message when a field has several', () => {
    const error = new ApiError({
      ...REAL_422,
      errors: [
        { field: 'body.name', message: 'Too long' },
        { field: 'body.name', message: 'Already used' },
      ],
    })
    expect(toFormFieldErrors(error)).toEqual([
      { name: 'name', message: 'Too long' },
    ])
  })

  it('returns nothing for an error without field errors', () => {
    expect(toFormFieldErrors(new ApiError(makeProblem()))).toEqual([])
    expect(toFormFieldErrors(new Error('network down'))).toEqual([])
    expect(toFormFieldErrors(undefined)).toEqual([])
  })
})

// ============================================================================
// Role refusals (a 403 problem body with `role` and `required_role`)
// ============================================================================

describe('role refusals', () => {
  const REFUSAL_DETAIL =
    'This needs the operator role or higher. You are signed in as viewer.'

  it('reads role and required_role from a 403', () => {
    const error = new ApiError(
      makeProblem({
        status: 403,
        detail: REFUSAL_DETAIL,
        extensions: { role: 'viewer', required_role: 'operator' },
      })
    )
    expect(error.role).toBe('viewer')
    expect(error.requiredRole).toBe('operator')
    expect(error.isRoleRefusal()).toBe(true)
    expect(toRoleRefusal(error)).toEqual({
      role: 'viewer',
      requiredRole: 'operator',
      detail: REFUSAL_DETAIL,
    })
  })

  it('also reads a camelCase requiredRole', () => {
    const error = new ApiError(
      makeProblem({
        status: 403,
        extensions: { role: 'operator', requiredRole: 'owner' },
      })
    )
    expect(error.requiredRole).toBe('owner')
    expect(error.isRoleRefusal()).toBe(true)
    expect(toRoleRefusal(error)?.requiredRole).toBe('owner')
  })

  it('reads no roles from a status other than 403', () => {
    const error = new ApiError(
      makeProblem({
        status: 401,
        extensions: { role: 'viewer', required_role: 'operator' },
      })
    )
    expect(error.role).toBeNull()
    expect(error.requiredRole).toBeNull()
    expect(error.isRoleRefusal()).toBe(false)
    expect(toRoleRefusal(error)).toBeNull()
  })

  it('is not a role refusal when a 403 names no required role', () => {
    const error = new ApiError(
      makeProblem({ status: 403, extensions: { role: 'viewer' } })
    )
    expect(error.role).toBe('viewer')
    expect(error.requiredRole).toBeNull()
    expect(error.isRoleRefusal()).toBe(false)
    expect(toRoleRefusal(error)).toBeNull()
  })

  it('ignores a required_role that is not a role', () => {
    const error = new ApiError(
      makeProblem({ status: 403, extensions: { required_role: 'admin' } })
    )
    expect(error.isRoleRefusal()).toBe(false)
  })

  it('gives null for anything that is not an ApiError', () => {
    expect(toRoleRefusal(new Error('nope'))).toBeNull()
    expect(toRoleRefusal(null)).toBeNull()
    expect(
      toRoleRefusal({ status: 403, extensions: { required_role: 'operator' } })
    ).toBeNull()
  })

  it("reads the contract's 403 body through ProblemDetailSchema", () => {
    const parsed = ProblemDetailSchema.parse({
      type: 'urn:problem-type:forbidden',
      title: 'Forbidden',
      status: 403,
      detail: REFUSAL_DETAIL,
      role: 'viewer',
      required_role: 'operator',
    })
    const error = new ApiError(parsed)
    expect(error.requiredRole).toBe('operator')
    expect(error.role).toBe('viewer')
    expect(toRoleRefusal(error)).toEqual({
      role: 'viewer',
      requiredRole: 'operator',
      detail: REFUSAL_DETAIL,
    })
  })
})
