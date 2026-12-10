// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import {
  assetTagTypePresentation,
  UNCOMMISSIONED_TAG_PRESENTATION,
} from '../../../entities/asset-tag/model/tag-type-presentation'
import { registeredAssetTagTypes } from '../../../shared/lib/asset-tag-type-slots'

export interface LegendRow {
  readonly key: string
  readonly label: string
  readonly color: string
}

/**
 * The legend's rows: the types the packs describe, in their order, then any
 * other type a tag on the map carries, then "Uncommissioned".
 */
export function legendRows(
  mapTypes: readonly (string | null)[] = []
): LegendRow[] {
  const keys = new Set(registeredAssetTagTypes().keys())
  for (const type of mapTypes) {
    if (type) keys.add(type)
  }
  return [
    ...[...keys].map(key => ({ key, ...assetTagTypePresentation(key) })),
    { key: 'uncommissioned', ...UNCOMMISSIONED_TAG_PRESENTATION },
  ]
}
