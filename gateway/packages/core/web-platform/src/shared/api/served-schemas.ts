// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Responses as any product serves them, where the generated schema is
 * narrower.
 *
 * This client is generated from the product-neutral spec, the reference
 * application's, and the framework's hooks serve every product. Parse these
 * responses with the schemas here, never with the generated ones.
 *
 * A product's packs fill fields of their own on some responses, and a pack's
 * code reads them off the response the framework fetched: a kind's
 * primary-value cell in the device list, a kind's detail panel. Parsed with a
 * generated schema alone, zod drops every key that schema does not name, so a
 * pack's field would be gone before its code saw it. Those schemas check the
 * framework's fields and keep the rest as they came.
 *
 * The asset tag types are the values a product's packs declare, and the spec
 * lists only the reference application's. Each schema here reads a type as
 * any string, as the alarm list reads an alarm type: one product's types must
 * never fail its tag list. The gateway refuses a commission of a type its
 * product does not list at `GET /asset-tags/types`.
 */
import { z } from 'zod'

import type {
  AssetTagType,
  CommissionAssetTagRequest,
} from './generated/types.gen'
import {
  zAssetTagCommissioningRecord,
  zAssetTagSummary,
  zAssetTagTypeInfo,
  zDashboardStatsResponse,
  zPowerStatus,
  zNodeDetail,
  zNodeLiveStatus,
  zNodeSummaryFlat,
} from './generated/zod.gen'

/** `GET /monitoring/dashboard`: the fleet counts, with each pack's aggregates. */
export const zServedDashboardStats = zDashboardStatsResponse.passthrough()

/** `GET /nodes`: a device list row, with the fields a pack fills. */
export const zServedNodeSummary = zNodeSummaryFlat.passthrough()

/**
 * A device's power status, with the fields a product's own power model adds
 * (its `power_status` response model): the generated one is the core's
 * generic reading.
 */
export const zServedPowerStatus = zPowerStatus.passthrough()

/** A device's status, nesting the served power status. */
export const zServedNodeLiveStatus = zNodeLiveStatus
  .extend({ power: z.union([zServedPowerStatus, z.null()]) })
  .passthrough()

/**
 * `GET /nodes/{id}`: a device's detail, with the fields a pack fills, at
 * the top and in its status's power.
 */
export const zServedNodeDetail = zNodeDetail
  .extend({ status: zServedNodeLiveStatus })
  .passthrough()

const zServedAssetTagType = z.string().transform(type => type as AssetTagType)

export const zServedAssetTagSummary = zAssetTagSummary.extend({
  commissionedType: zServedAssetTagType.nullable(),
})

/**
 * `GET /asset-tags/types`. A product's pack may serve a type's preset under a
 * name of its own (the gateway's `asset_tag_types` response slot), so the
 * framework's `preset` may be absent and the pack's field is kept for the
 * pack's own code.
 */
export const zServedAssetTagTypesResponse = z.object({
  types: z.array(
    zAssetTagTypeInfo
      .extend({
        id: zServedAssetTagType,
        preset: zAssetTagTypeInfo.shape.preset.optional(),
      })
      .passthrough()
  ),
})

export const zServedAssetTagCommissioningRecord =
  zAssetTagCommissioningRecord.extend({ type: zServedAssetTagType })

/** A commission request, for any type the product lists. */
export type ServedCommissionAssetTagRequest = Omit<
  CommissionAssetTagRequest,
  'type'
> & { type: string }
