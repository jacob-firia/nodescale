// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { afterEach, describe, expect, it } from 'vitest'

import { composeWebPack } from '../../../app/compose-web-pack'
import { clearAssetTagTypes } from '../../../shared/lib/asset-tag-type-slots'
import { legendRows } from './site-map-viewer-site-map-legend.vm'

describe('legendRows', () => {
  afterEach(() => clearAssetTagTypes())

  it('lists only Uncommissioned when no pack describes a type and no tag has one', () => {
    expect(legendRows([null])).toEqual([
      { key: 'uncommissioned', label: 'Uncommissioned', color: '#8b9099' },
    ])
  })

  it("lists a pack's types in its order, before Uncommissioned", () => {
    composeWebPack({
      id: 'probe',
      assetTagTypes: {
        survey: { label: 'Survey', color: '#111111' },
        locate: { label: 'Locate', color: '#222222' },
      },
    })

    expect(legendRows().map(row => row.key)).toEqual([
      'survey',
      'locate',
      'uncommissioned',
    ])
    expect(legendRows()[0]).toEqual({
      key: 'survey',
      label: 'Survey',
      color: '#111111',
    })
  })

  it('adds a type a tag on the map carries that no pack describes, in its own words', () => {
    composeWebPack({
      id: 'probe',
      assetTagTypes: { survey: { label: 'Survey', color: '#111111' } },
    })

    const rows = legendRows(['site_check', 'survey', null, 'site_check'])

    expect(rows.map(row => row.key)).toEqual([
      'survey',
      'site_check',
      'uncommissioned',
    ])
    expect(rows[1]!.label).toBe('Site Check')
  })
})
