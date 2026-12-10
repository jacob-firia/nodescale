// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import { ApiError } from '../../shared/lib'

import { commandErrorLine } from './device-commands'

/** A refusal as the API client raises it, in the gateway's words. */
function refusal(status: number, detail: string): ApiError {
  return new ApiError({
    type: 'about:blank',
    title: detail,
    status,
    detail,
    requestId: 'r',
  })
}

describe('commandErrorLine', () => {
  it("prefixes the gateway's detail with the HTTP status", () => {
    expect(commandErrorLine(refusal(504, 'no reply in 10 s'))).toBe(
      '[504] no reply in 10 s'
    )
    expect(commandErrorLine(refusal(503, 'Service Unavailable'))).toBe(
      '[503] Service Unavailable'
    )
  })

  it('marks a failure that never reached the gateway as an error', () => {
    expect(commandErrorLine(new TypeError('Failed to fetch'))).toBe(
      '[error] Failed to fetch'
    )
    expect(commandErrorLine('boom')).toBe('[error] Unknown error')
  })
})
