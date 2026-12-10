// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from 'vitest'
import { ProblemDetailSchema } from './common.schema'

/**
 * Problem bodies exactly as gateway-server sends them. Its ProblemDetail
 * model serialises the request id as `request_id`, and leaves `detail` out
 * when there is none.
 */
const SERVER_422 = {
  type: 'urn:problem-type:validation-error',
  title: 'Validation Error',
  status: 422,
  detail: 'Request validation failed',
  instance: '/api/v1/gateway/display-units',
  request_id: '4656c268-e821-45f9-aed2-9a0624d6329a',
  errors: [
    {
      field: 'body.temperatureUnit',
      message: "String should match pattern '^[CF]$'",
      type: 'string_pattern_mismatch',
    },
  ],
}

const SERVER_404 = {
  type: 'urn:problem-type:profile-not-found',
  title: 'Not Found',
  status: 404,
  detail: "Profile 'nope' not found",
  request_id: '43b68ff1-a42a-4ea1-9425-fa3291b94ea5',
}

describe('ProblemDetailSchema', () => {
  it('reads a server 422 with its per-field errors', () => {
    const result = ProblemDetailSchema.safeParse(SERVER_422)
    expect(result.success).toBe(true)
    expect(result.data?.errors).toEqual([
      {
        field: 'body.temperatureUnit',
        message: "String should match pattern '^[CF]$'",
        type: 'string_pattern_mismatch',
      },
    ])
  })

  it('reads the request id the server spells request_id', () => {
    const result = ProblemDetailSchema.safeParse(SERVER_404)
    expect(result.success).toBe(true)
    expect(result.data?.requestId).toBe('43b68ff1-a42a-4ea1-9425-fa3291b94ea5')
    expect(result.data?.type).toBe('urn:problem-type:profile-not-found')
  })

  it('still reads a camelCase requestId', () => {
    const result = ProblemDetailSchema.safeParse({
      ...SERVER_404,
      request_id: undefined,
      requestId: 'req-1',
    })
    expect(result.data?.requestId).toBe('req-1')
  })

  it('uses the title when the server sends no detail', () => {
    const result = ProblemDetailSchema.safeParse({
      ...SERVER_404,
      detail: undefined,
    })
    expect(result.success).toBe(true)
    expect(result.data?.detail).toBe('Not Found')
  })

  it('has no field errors when the server sends none', () => {
    expect(ProblemDetailSchema.parse(SERVER_404).errors).toBeUndefined()
  })

  it('keeps the limit and unit a field went over', () => {
    const result = ProblemDetailSchema.parse({
      ...SERVER_422,
      errors: [
        {
          field: 'body.alarmThresholds.alarms.0.rateLimit',
          message: 'The rise limit can be at most 20 °C/min.',
          type: 'above_hard_limit',
          limit: 20,
          unit: '°C/min',
        },
      ],
    })
    expect(result.errors?.[0]).toMatchObject({ limit: 20, unit: '°C/min' })
  })

  it('keeps extension members, such as who saved a profile since', () => {
    const result = ProblemDetailSchema.parse({
      type: 'urn:problem-type:profile-version-conflict',
      title: 'Conflict',
      status: 409,
      detail: 'This profile was saved by j.smith since you opened it.',
      request_id: 'req-9',
      expectedVersion: 2,
      currentVersion: 3,
      savedBy: 'j.smith',
      savedAt: '2026-10-08T10:10:00Z',
    })
    expect(result.extensions).toEqual({
      expectedVersion: 2,
      currentVersion: 3,
      savedBy: 'j.smith',
      savedAt: '2026-10-08T10:10:00Z',
    })
    expect(result.requestId).toBe('req-9')
  })

  it('has no extensions when the server adds none', () => {
    expect(ProblemDetailSchema.parse(SERVER_404).extensions).toEqual({})
  })
})
