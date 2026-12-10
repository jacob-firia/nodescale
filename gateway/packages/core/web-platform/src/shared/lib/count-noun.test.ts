// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import { countNoun } from './count-noun'

describe('countNoun', () => {
  it('is singular for one', () => {
    expect(countNoun(1, 'data point')).toBe('1 data point')
  })

  it('is plural for none and for many', () => {
    expect(countNoun(0, 'data point')).toBe('0 data points')
    expect(countNoun(1440, 'data point')).toBe('1,440 data points')
  })

  it('takes an irregular plural', () => {
    expect(countNoun(2, 'battery', 'batteries')).toBe('2 batteries')
  })
})
