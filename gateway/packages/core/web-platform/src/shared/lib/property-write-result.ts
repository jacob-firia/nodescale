// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Pure helper for detecting rejected device property writes.
 *
 * The gateway's property-write endpoints (`PUT /nodes/{id}/properties`,
 * `PATCH /nodes/{id}/advanced/properties/{fs}/{prop}`) report rejection
 * INSIDE an HTTP 200 envelope: `status` is `'queued'` only when the whole
 * write was accepted, and `'partial'` / `'failed'` / `'invalid'` otherwise,
 * with the reason in `failedProperties` (e.g.
 * `node: ["do_id: Not delivered — device is offline"]`).
 *
 * `'partial'` is the mixed-batch outcome: some properties were queued and
 * others refused. It is a rejection here on purpose — a caller that fired one
 * gesture and got half of it through has not had its request satisfied, and
 * saying otherwise is how a control ends up reporting success for a command
 * the device never received. Surfaces that want to keep the accepted half
 * visible read `appliedProperties` instead of using this helper.
 *
 * Mutations must call this inside `mutationFn` right after `mutateResource`
 * resolves and throw on a non-null return — throwing there (NOT in
 * `onSuccess`, which does not trigger `onError` in TanStack Query v5) routes
 * the rejection through the mutation's normal error path.
 */

import { ApiError } from './api-errors'


/**
 * The gateway answered, and its answer was "I did not store this".
 *
 * A subclass rather than a flag on a plain `Error`, so `err.message` still
 * carries the server's own reason and every existing call site that shows it
 * keeps working untouched.
 */
export class PropertyWriteRejectedError extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'PropertyWriteRejectedError'
  }
}

/**
 * Did the gateway tell us it did not store this write?
 *
 * Not the same question as "did the write fail", and the difference is the
 * whole point. A caller that optimistically showed the new value needs to put
 * the old one back only when nothing was stored. Where we simply never heard
 * an answer, the write may well have landed — the gateway commits before it
 * responds — so restoring the old value would assert something we do not know
 * and would visibly undo a change that actually took effect.
 *
 * True for two shapes, both of which are the gateway speaking:
 *
 * - a rejection reported inside a 200 envelope
 *   (:class:`PropertyWriteRejectedError`), and
 * - any 4xx: a refused coordinate, a deleted node, a conflict.
 *
 * False for everything else, deliberately: 5xx and a bare transport failure
 * are both indeterminate, and a response body that failed schema validation
 * means the write succeeded and only our reading of the reply is broken.
 *
 * The upper bound matters as much as the lower one. A non-JSON body produces
 * an `ApiError` whose `status` is the response's own — which can be **200** —
 * so a plain `status < 500` test would classify a probably-successful write
 * as a refusal.
 */
export function isWriteRefusal(err: unknown): boolean {
  if (err instanceof PropertyWriteRejectedError) return true
  return err instanceof ApiError && err.status >= 400 && err.status < 500
}

interface PropertyWriteResponseLike {
  readonly status: string
  readonly message?: string | null
  readonly failedProperties?: { [key: string]: Array<string> } | null
}

/**
 * Return the rejection reason for a property-write response, or null when
 * the whole write was accepted (`status === 'queued'`).
 *
 * The most specific reason wins: the first `failedProperties` message
 * (which names the blocking property or device state), then the top-level
 * `message`, then a generic fallback.
 */
export function getPropertyWriteRejection(
  response: PropertyWriteResponseLike
): string | null {
  if (response.status === 'queued') return null
  for (const messages of Object.values(response.failedProperties ?? {})) {
    const first = messages[0]
    if (first !== undefined) return first
  }
  return response.message || `Property write rejected (${response.status})`
}

/**
 * Throw when a property-write response reports rejection. Convenience for
 * mutationFn bodies that don't need the message separately.
 */
export function assertPropertyWriteAccepted(
  response: PropertyWriteResponseLike
): void {
  const rejection = getPropertyWriteRejection(response)
  if (rejection !== null) throw new PropertyWriteRejectedError(rejection)
}
