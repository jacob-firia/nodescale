// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { ApiError } from '../../../shared/lib/api-errors'

/**
 * A refused request in the gateway's own words. Anything else (no answer at
 * all, an answer the page cannot read) is `fallback`: a browser's own message,
 * such as "Failed to fetch", tells a person nothing.
 */
export function failureWords(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.detail : fallback
}
