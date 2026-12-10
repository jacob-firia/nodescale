// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'

import { QUALITY_PRESENTATION, qualityPresentation } from './device-quality'

describe('qualityPresentation (going-gray)', () => {
  it('maps good to a normal, non-muted treatment', () => {
    expect(qualityPresentation('good')).toEqual({
      color: 'thermal-normal',
      label: 'Live',
      muted: false,
    })
  })

  it('maps stale to a muted "last known" treatment', () => {
    expect(qualityPresentation('stale')).toMatchObject({
      label: 'Last known',
      muted: true,
    })
  })

  it('maps bad to the offline token, muted', () => {
    expect(qualityPresentation('bad')).toMatchObject({
      color: 'thermal-offline',
      muted: true,
    })
  })

  it('covers exactly the three tiers', () => {
    expect(Object.keys(QUALITY_PRESENTATION).sort()).toEqual([
      'bad',
      'good',
      'stale',
    ])
  })
})
