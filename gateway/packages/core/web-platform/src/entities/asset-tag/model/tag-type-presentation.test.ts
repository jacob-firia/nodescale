// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it } from 'vitest'

import { composeWebPack } from '../../../app/compose-web-pack'
import { clearAssetTagTypes } from '../../../shared/lib/asset-tag-type-slots'
import { assetTagTypePresentation } from './tag-type-presentation'

describe('assetTagTypePresentation', () => {
  afterEach(() => clearAssetTagTypes())

  it('draws a tag with no type as uncommissioned', () => {
    expect(assetTagTypePresentation(null)).toEqual({
      label: 'Uncommissioned',
      color: '#8b9099',
    })
    expect(assetTagTypePresentation(undefined)).toEqual(
      assetTagTypePresentation(null)
    )
  })

  it('draws a type as the pack that declares it describes it', () => {
    composeWebPack({
      id: 'probe',
      assetTagTypes: { survey: { label: 'Site Survey', color: '#123456' } },
    })

    expect(assetTagTypePresentation('survey')).toEqual({
      label: 'Site Survey',
      color: '#123456',
    })
  })

  it('draws a type no pack describes in its own words and a neutral colour', () => {
    const drawn = assetTagTypePresentation('spot_check')

    expect(drawn.label).toBe('Spot Check')
    expect(drawn.color).not.toBe(assetTagTypePresentation(null).color)
  })

  it('takes the later pack where two describe one type', () => {
    composeWebPack({
      id: 'first',
      assetTagTypes: { survey: { label: 'First', color: '#111111' } },
    })
    composeWebPack({
      id: 'second',
      assetTagTypes: { survey: { label: 'Second', color: '#222222' } },
    })

    expect(assetTagTypePresentation('survey').label).toBe('Second')
  })
})
