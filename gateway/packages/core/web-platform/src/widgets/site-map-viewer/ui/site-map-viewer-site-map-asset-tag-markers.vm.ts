// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type {
  AssetTagSummary,
  NodeSummaryFlat,
} from '../../../shared/api/generated/types.gen'
import { formatMac, formatRssiDbm } from '../../../shared/lib/asset-tag-formatters'
import type { AssetTagType } from '../../../entities/asset-tag/model/tag-type-presentation'

import {
  ringRadiusFor,
  seedAngleForAnchor,
  slotAngle,
} from '../lib/single-anchor-tag-fanout'

interface AssetTagMarkerInputs {
  readonly tags: readonly AssetTagSummary[]
  readonly nodes: readonly NodeSummaryFlat[]
}

interface AssetTagMarkerCommon {
  readonly mac: string
  readonly macFormatted: string
  readonly rssiLabel: string
  readonly nodeName: string
  readonly commissionedType: AssetTagType | null
  readonly label: string | null
}

export interface TriangulatedAssetTagMarkerVM extends AssetTagMarkerCommon {
  readonly kind: 'triangulated'
  readonly center: readonly [number, number]
}

export interface SingleAnchorAssetTagMarkerVM extends AssetTagMarkerCommon {
  readonly kind: 'single_anchor'
  /** Anchor node's lat/lng — the center of the fanout ring. */
  readonly anchorLatLng: readonly [number, number]
  /** This tag's index within the (sorted) group of co-anchored tags. */
  readonly slotIndex: number
  /** Total number of single-anchor tags sharing this anchor. */
  readonly slotCount: number
  /** Ring radius in pixels (widens as `slotCount` grows). */
  readonly ringRadiusPx: number
  /** Angle (degrees) on the ring this tag sits at. */
  readonly angleDeg: number
}

export type AssetTagMarkerVM =
  | TriangulatedAssetTagMarkerVM
  | SingleAnchorAssetTagMarkerVM

export function toAssetTagMarkerVMs(
  inputs: AssetTagMarkerInputs
): readonly AssetTagMarkerVM[] {
  const { tags, nodes } = inputs
  const nameByDeviceId = new Map(nodes.map(w => [w.macAddress, w.name]))

  const withPosition = tags.filter(
    (
      t
    ): t is AssetTagSummary & {
      position: NonNullable<AssetTagSummary['position']>
    } => t.position != null
  )

  // Group single-anchor-proximity tags by the strongest-signal observer
  // (their visual anchor on the map). `strongestDeviceId` is stable
  // across polls; `lastSeenBy` flips with whichever node reported
  // most recently, which would shuffle the fanout group on every
  // refetch and visually re-shuffle the markers.
  const singleByAnchor = new Map<string, AssetTagSummary[]>()
  for (const t of withPosition) {
    if (t.position.method !== 'single_anchor_proximity') continue
    const list = singleByAnchor.get(t.strongestDeviceId) ?? []
    list.push(t)
    singleByAnchor.set(t.strongestDeviceId, list)
  }
  for (const list of singleByAnchor.values()) {
    list.sort((a, b) => a.mac.localeCompare(b.mac))
  }

  return withPosition.map((tag): AssetTagMarkerVM => {
    const common: AssetTagMarkerCommon = {
      mac: tag.mac,
      macFormatted: formatMac(tag.mac),
      rssiLabel: formatRssiDbm(tag.strongestRssiDbm),
      nodeName:
        nameByDeviceId.get(tag.strongestDeviceId) ?? tag.strongestDeviceId,
      commissionedType: (tag.commissionedType as AssetTagType | null) ?? null,
      label: tag.label ?? null,
    }

    if (tag.position.method === 'single_anchor_proximity') {
      const group = singleByAnchor.get(tag.strongestDeviceId)!
      const slotIndex = group.findIndex(t => t.mac === tag.mac)
      const slotCount = group.length
      const seedDeg = seedAngleForAnchor(tag.strongestDeviceId)
      return {
        ...common,
        kind: 'single_anchor',
        anchorLatLng: [tag.position.lat, tag.position.lng] as const,
        slotIndex,
        slotCount,
        ringRadiusPx: ringRadiusFor(slotCount),
        angleDeg: slotAngle(seedDeg, slotIndex, slotCount),
      }
    }

    return {
      ...common,
      kind: 'triangulated',
      center: [tag.position.lat, tag.position.lng] as const,
    }
  })
}
