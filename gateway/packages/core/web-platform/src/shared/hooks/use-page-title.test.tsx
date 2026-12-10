// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { renderHook } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import {
  formatPageTitle,
  registerAppName,
  usePageTitle,
} from './use-page-title'

afterEach(() => {
  registerAppName('')
})

describe('formatPageTitle', () => {
  it('joins the page and the registered app name', () => {
    registerAppName('Site Operations')
    expect(formatPageTitle('Settings')).toBe('Settings | Site Operations')
  })

  it('is the app name alone when the page has no title', () => {
    registerAppName('Field Console')
    expect(formatPageTitle()).toBe('Field Console')
  })

  it('is the page title alone when no app name is registered', () => {
    expect(formatPageTitle('Site Map')).toBe('Site Map')
  })
})

describe('usePageTitle', () => {
  it('sets the document title with the registered app name', () => {
    registerAppName('Field Console')
    renderHook(() => usePageTitle('Alarms'))
    expect(document.title).toBe('Alarms | Field Console')
  })
})
