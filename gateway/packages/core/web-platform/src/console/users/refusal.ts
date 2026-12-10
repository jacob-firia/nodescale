// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { ApiError } from '../../shared/lib'

/** A refusal shown in an alert: the gateway's own title and words. */
export interface Refusal {
  readonly title: string
  readonly body: string
}

const FALLBACK: Refusal = {
  title: 'Not saved',
  body: 'The gateway did not answer. Try again.',
}

/** The gateway's problem title and detail, or a plain "not saved" when it gave none. */
export function refusalWords(error: unknown): Refusal {
  if (error instanceof ApiError) return { title: error.title, body: error.detail }
  return FALLBACK
}
