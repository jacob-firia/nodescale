// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect, afterEach } from 'vitest'
import { renderWithProviders, screen, cleanup } from '../test-utils/render'
import { AlarmCountBadge } from './alarm-count-badge'

describe('AlarmCountBadge', () => {
  afterEach(cleanup)

  it('names one alarm in the singular and more in the plural', () => {
    renderWithProviders(<AlarmCountBadge count={1} />)
    expect(screen.getByLabelText('1 alarm')).toBeTruthy()
    cleanup()
    renderWithProviders(<AlarmCountBadge count={4} />)
    expect(screen.getByLabelText('4 alarms')).toBeTruthy()
  })
})
