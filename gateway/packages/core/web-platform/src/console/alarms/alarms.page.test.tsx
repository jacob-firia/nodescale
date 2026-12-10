// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The Alarms page names itself: its title is the page heading, which the
 * shell draws in the header band (and on a phone, in the title row), as every
 * other page's is.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, screen } from '@testing-library/react'

import { renderWithApp } from '../test-utils/render'
import { AlarmsPage } from './alarms.page'

afterEach(cleanup)

describe('the Alarms page', () => {
  beforeEach(() => {
    // The heading does not wait on the gateway.
    vi.stubGlobal(
      'fetch',
      vi.fn(() => new Promise(() => {}))
    )
  })
  afterEach(() => vi.unstubAllGlobals())

  it('carries the title "Alarms"', async () => {
    renderWithApp(<AlarmsPage />)

    expect(
      await screen.findByRole('heading', { level: 2, name: 'Alarms' })
    ).toBeTruthy()
  })
})
