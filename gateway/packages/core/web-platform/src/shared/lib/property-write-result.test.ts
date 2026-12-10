// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from 'vitest'
import { ZodError } from 'zod'
import {
  getPropertyWriteRejection,
  assertPropertyWriteAccepted,
  isWriteRefusal,
  PropertyWriteRejectedError,
} from './property-write-result'
import { ApiError, ValidationError } from './api-errors'
import { NODE_SET } from '../config'

function apiError(status: number): ApiError {
  return new ApiError({
    type: 'about:blank',
    title: 'Test',
    status,
    detail: `status ${status}`,
    requestId: 'req-test',
  })
}

describe('getPropertyWriteRejection', () => {
  it('queued → null (write accepted)', () => {
    expect(
      getPropertyWriteRejection({
        status: 'queued',
        message: 'Properties queued for node wp-1',
        failedProperties: {},
      })
    ).toBeNull()
  })

  it('failed with a device-state refusal → the named-property message', () => {
    expect(
      getPropertyWriteRejection({
        status: 'failed',
        message: 'Properties failed for node wp-1',
        failedProperties: {
          [NODE_SET]: [
            'do_id: Not delivered — device has not connected to this gateway',
          ],
        },
      })
    ).toBe('do_id: Not delivered — device has not connected to this gateway')
  })

  it('partial → a rejection, naming what did not go', () => {
    // A mixed batch: the persistent property queued, the one-shot did not.
    // Half a gesture is not the gesture, so the caller must not proceed as
    // though the command landed.
    expect(
      getPropertyWriteRejection({
        status: 'partial',
        message: 'Properties partial for node wp-1',
        failedProperties: {
          [NODE_SET]: ['do_id: Not delivered — device is offline'],
        },
      })
    ).toBe('do_id: Not delivered — device is offline')
  })

  it('failed with _node reason → that message (single-property endpoint)', () => {
    expect(
      getPropertyWriteRejection({
        status: 'failed',
        message: 'Properties failed for node wp-1',
        failedProperties: {
          _node: ['envsns.heater_en: Not delivered — device is offline'],
        },
      })
    ).toBe('envsns.heater_en: Not delivered — device is offline')
  })

  it('invalid with property-keyed errors → first message', () => {
    expect(
      getPropertyWriteRejection({
        status: 'invalid',
        message: 'Properties invalid for node wp-1',
        failedProperties: {
          bogus_feature: ['Unknown feature set: bogus_feature'],
        },
      })
    ).toBe('Unknown feature set: bogus_feature')
  })

  it('failed with null failedProperties → falls back to message', () => {
    expect(
      getPropertyWriteRejection({
        status: 'failed',
        message: 'Properties failed for node wp-1',
        failedProperties: null,
      })
    ).toBe('Properties failed for node wp-1')
  })

  it('failed with empty arrays and no message → generic fallback naming the status', () => {
    expect(
      getPropertyWriteRejection({
        status: 'failed',
        failedProperties: { _node: [] },
      })
    ).toBe('Property write rejected (failed)')
  })
})

describe('assertPropertyWriteAccepted', () => {
  it('does not throw for queued', () => {
    expect(() =>
      assertPropertyWriteAccepted({ status: 'queued' })
    ).not.toThrow()
  })

  it('throws the rejection reason for failed', () => {
    expect(() =>
      assertPropertyWriteAccepted({
        status: 'failed',
        failedProperties: { _node: ['Node has no connected node'] },
      })
    ).toThrow('Node has no connected node')
  })

  it('throws for partial — a half-applied write is not an accepted one', () => {
    expect(() =>
      assertPropertyWriteAccepted({
        status: 'partial',
        failedProperties: {
          [NODE_SET]: ['do_id: Not delivered — device is offline'],
        },
      })
    ).toThrow('do_id: Not delivered — device is offline')
  })
})

describe('isWriteRefusal', () => {
  /*
   * The question this answers is NOT "did the write fail" — it is "did the
   * gateway tell us it did not store this". Those differ exactly where it
   * matters. The site map snaps a dragged marker to its new spot before the
   * request goes out, so a `true` here puts the marker back. Answering `true`
   * when we simply never heard back moves a pin the gateway did save, and the
   * operator has no way to tell that from a refusal.
   *
   * Anything indeterminate therefore answers `false`: the write commits
   * server-side before the response is built, so a 500 or a dropped socket
   * leaves us genuinely not knowing, and asserting "nothing was stored" would
   * be a guess dressed as a fact.
   */

  it('a tagged in-band rejection is a refusal', () => {
    expect(isWriteRefusal(new PropertyWriteRejectedError('refused'))).toBe(true)
  })

  it.each([400, 404, 409, 422])('HTTP %i is a refusal', status => {
    expect(isWriteRefusal(apiError(status))).toBe(true)
  })

  it.each([500, 502, 503])('HTTP %i is not a refusal — the write may have landed', status => {
    expect(isWriteRefusal(apiError(status))).toBe(false)
  })

  it('an ApiError carrying status 200 is not a refusal', () => {
    // A non-JSON body on a 200 response builds an ApiError whose status is
    // the response's own 200. A `< 500` bound would read that as a refusal
    // and roll back a write that very likely landed.
    expect(isWriteRefusal(apiError(200))).toBe(false)
  })

  it('a response that failed schema validation is not a refusal', () => {
    // The envelope parsed as far as HTTP is concerned: the gateway answered
    // 200 and did the work. Only our reading of the body is broken.
    expect(isWriteRefusal(new ValidationError(new ZodError([])))).toBe(false)
  })

  it('a raw transport failure is not a refusal', () => {
    // What `fetch` throws when the socket drops, DNS fails, or the request
    // times out. We never got an answer, so there is nothing to believe.
    expect(isWriteRefusal(new TypeError('Failed to fetch'))).toBe(false)
  })

  it('a plain Error is not a refusal', () => {
    expect(isWriteRefusal(new Error('something else'))).toBe(false)
  })

  it('a non-Error value is not a refusal', () => {
    expect(isWriteRefusal('nope')).toBe(false)
    expect(isWriteRefusal(null)).toBe(false)
    expect(isWriteRefusal(undefined)).toBe(false)
  })
})

describe('PropertyWriteRejectedError', () => {
  it('carries the rejection reason as its message', () => {
    // Seven call sites show `err.message` to an operator. Subclassing rather
    // than adding a flag is what keeps every one of them working unchanged.
    let thrown: unknown
    try {
      assertPropertyWriteAccepted({
        status: 'failed',
        failedProperties: { _node: ['Node has no connected node'] },
      })
    } catch (err) {
      thrown = err
    }
    expect(thrown).toBeInstanceOf(PropertyWriteRejectedError)
    expect((thrown as Error).message).toBe('Node has no connected node')
  })

  it('is still an Error, so existing catch blocks keep working', () => {
    expect(new PropertyWriteRejectedError('x')).toBeInstanceOf(Error)
  })
})
