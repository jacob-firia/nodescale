// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Common API Schemas
 *
 * Shared schemas for response envelopes, pagination, and error responses.
 * These form the foundation that all domain schemas build upon.
 * Backend now emits camelCase JSON directly via CamelModel.
 */

import { z } from 'zod'
import { zResponseMeta } from '../api/generated/zod.gen'

// ============================================================================
// Pagination
// ============================================================================

/** Pagination parameters for API requests (page-based) */
export interface PaginationParams {
  page?: number
  pageSize?: number
}

/** Build query string parameters for pagination */
export function buildPaginationQuery(
  params?: PaginationParams
): URLSearchParams {
  const searchParams = new URLSearchParams()
  if (params?.page !== undefined) {
    searchParams.set('page', String(params.page))
  }
  if (params?.pageSize !== undefined) {
    searchParams.set('pageSize', String(params.pageSize))
  }
  return searchParams
}

// ============================================================================
// API Response Wrappers
// ============================================================================

/**
 * Build a schema for a single-resource API response envelope.
 * Unwraps { meta, data } and validates the data with the provided schema.
 */
export function buildApiResponseSchema<T extends z.ZodTypeAny>(dataSchema: T) {
  return z.object({
    meta: zResponseMeta,
    data: dataSchema,
  })
}

// ============================================================================
// Error Response (RFC 9457)
// ============================================================================

/** One field the server rejected, as listed in a 422's `errors`. */
const ProblemFieldErrorSchema = z.object({
  /** Dotted path, e.g. `body.alarmThresholds.alarms.3.thresholdTrip`. */
  field: z.string(),
  message: z.string(),
  type: z.string().optional(),
  /** The limit a value went over, so a client can say what to type. */
  limit: z.number().optional(),
  /** The unit of `limit` (always Celsius-based, e.g. `°C`, `°C/min`). */
  unit: z.string().optional(),
})

/** Problem members every problem carries; anything else is an extension. */
const PROBLEM_MEMBERS = new Set([
  'type',
  'title',
  'status',
  'detail',
  'requestId',
  'request_id',
  'instance',
  'errors',
])

/**
 * Schema for RFC 9457 Problem Detail error response.
 *
 * gateway-server serialises its problem model without camelCase aliases, so
 * the request id arrives as `request_id`, and it omits `detail` when there is
 * none. Both spellings are read and normalised to `requestId`; a missing
 * detail falls back to the title. A 422 also carries `errors`, one entry per
 * rejected field, which forms map back onto their inputs. Any other member
 * is an RFC 9457 extension — the facts a client needs to act on that one
 * problem, such as who saved a profile since it was opened — and is kept
 * under `extensions`.
 */
export const ProblemDetailSchema = z
  .object({
    type: z.string(),
    title: z.string(),
    status: z.number(),
    detail: z.string().optional(),
    requestId: z.string().optional(),
    request_id: z.string().optional(),
    instance: z.string().optional(),
    errors: z.array(ProblemFieldErrorSchema).optional(),
  })
  .passthrough()
  .transform(
    ({
      request_id,
      requestId,
      detail,
      type,
      title,
      status,
      instance,
      errors,
      ...rest
    }) => ({
      type,
      title,
      status,
      instance,
      errors,
      detail: detail ?? title,
      requestId: requestId ?? request_id ?? 'unknown',
      extensions: Object.fromEntries(
        Object.entries(rest).filter(([key]) => !PROBLEM_MEMBERS.has(key))
      ),
    })
  )
