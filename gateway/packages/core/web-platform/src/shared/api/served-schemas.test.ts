// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'

import {
  zDashboardStatsResponse,
  zNodeDetail,
  zNodeLiveStatus,
  zNodeSummaryFlat,
} from './generated/zod.gen'
import {
  zServedAssetTagCommissioningRecord,
  zServedAssetTagSummary,
  zServedAssetTagTypesResponse,
  zServedDashboardStats,
  zServedNodeDetail,
  zServedNodeLiveStatus,
  zServedNodeSummary,
} from './served-schemas'

// A type no pack of the reference application declares: another product's.
const OTHER_PRODUCTS_TYPE = 'another_products_type'

// `partial()` keeps a schema's handling of keys it does not name, which is
// what these check, without a fixture for every field the framework requires.
describe('the served dashboard stats', () => {
  it('keep a field a pack adds', () => {
    const stats = { totalNodes: 3, packAggregate: 21.5 }

    expect(zServedDashboardStats.partial().parse(stats)).toEqual(stats)
    expect(zDashboardStatsResponse.partial().parse(stats)).toEqual({
      totalNodes: 3,
    })
  })
})

describe('the served node schemas', () => {
  it('keep a field a pack fills on the list row', () => {
    const row = { id: 'N-1', packReading: 12 }

    expect(zServedNodeSummary.partial().parse(row)).toEqual(row)
    expect(zNodeSummaryFlat.partial().parse(row)).toEqual({ id: 'N-1' })
  })

  it("keep the fields a product's power model adds to the detail's status", () => {
    const power = {
      vIn: null,
      iIn: null,
      vBat: 26.1,
      iBat: null,
      tmpBat: null,
      batSoc: 85,
      inputPowerWatts: null,
      batteryPowerWatts: null,
      chargeGate: { code: 'charging', label: 'Charging', detail: '', tone: 'success' },
    }
    expect(zServedNodeLiveStatus.partial().parse({ power })).toEqual({ power })
    expect(zNodeLiveStatus.partial().parse({ power }).power).not.toHaveProperty('chargeGate')
  })

  it('keep a field a pack fills on the detail', () => {
    const detail = { id: 'N-1', packReading: 5 }

    expect(zServedNodeDetail.partial().parse(detail)).toEqual(detail)
    expect(zNodeDetail.partial().parse(detail)).toEqual({ id: 'N-1' })
  })
})

describe('the served asset tag schemas', () => {
  it("read a type another product's pack declares", () => {
    const info = {
      id: OTHER_PRODUCTS_TYPE,
      displayName: 'Other',
      description: '',
      lightsLamp: false,
      preset: null,
    }
    expect(zServedAssetTagTypesResponse.parse({ types: [info] })).toEqual({
      types: [info],
    })

    // A pack that serves the preset under a name of its own keeps it.
    const packs = {
      id: OTHER_PRODUCTS_TYPE,
      displayName: 'Other',
      description: '',
      lightsLamp: false,
      packPreset: 2,
    }
    expect(zServedAssetTagTypesResponse.parse({ types: [packs] })).toEqual({
      types: [packs],
    })

    // `partial()` keeps the type field's handling, without a fixture for
    // every other field.
    expect(
      zServedAssetTagCommissioningRecord
        .partial()
        .parse({ type: OTHER_PRODUCTS_TYPE })
    ).toEqual({ type: OTHER_PRODUCTS_TYPE })
    expect(
      zServedAssetTagSummary
        .partial()
        .parse({ commissionedType: OTHER_PRODUCTS_TYPE })
    ).toEqual({ commissionedType: OTHER_PRODUCTS_TYPE })
  })
})
