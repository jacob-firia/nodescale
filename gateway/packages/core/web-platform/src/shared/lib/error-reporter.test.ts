// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  reportError,
  resetErrorReporter,
  setErrorReporter,
} from './error-reporter'

afterEach(() => {
  resetErrorReporter()
})

describe('error reporter', () => {
  it('reports nothing until a product registers a reporter', () => {
    expect(() => reportError(new Error('unseen'))).not.toThrow()
  })

  it('passes the error and its context to the registered reporter', () => {
    const reporter = vi.fn()
    setErrorReporter(reporter)
    const error = new Error('caught')
    reportError(error, { boundary: 'feature' })
    expect(reporter).toHaveBeenCalledWith(error, { boundary: 'feature' })
  })

  it('ignores a reporter that throws', () => {
    setErrorReporter(() => {
      throw new Error('reporter down')
    })
    expect(() => reportError(new Error('caught'))).not.toThrow()
  })

  it('goes quiet again after a reset', () => {
    const reporter = vi.fn()
    setErrorReporter(reporter)
    resetErrorReporter()
    reportError(new Error('after reset'))
    expect(reporter).not.toHaveBeenCalled()
  })
})
