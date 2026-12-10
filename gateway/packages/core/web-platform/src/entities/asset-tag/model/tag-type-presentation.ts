// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * How the console draws an asset tag's type: its label and its hex colour.
 * Consumed by the commissioning widget and the site map's markers and legend.
 *
 * The types are the product's packs': each pack declares its own to the
 * gateway and describes how to draw them in `WebPack.assetTagTypes`. A type no
 * pack describes keeps its own words in a neutral colour, and a tag with no
 * type reads "Uncommissioned" in grey.
 *
 * `color` is a hex string applied as a style (`style={{ background: ... }}`)
 * rather than a Mantine palette key, and the map derives a translucent fill
 * from it.
 */
import type { AssetTagTypePresentation } from '../../../device-registry/contract'
import { registeredAssetTagTypes } from '../../../shared/lib/asset-tag-type-slots'

/** An asset tag type's wire value: whatever the product's packs declare. */
export type AssetTagType = string

export type { AssetTagTypePresentation }

/** A tag no one has commissioned. */
export const UNCOMMISSIONED_TAG_PRESENTATION: AssetTagTypePresentation = {
  label: 'Uncommissioned',
  color: '#8b9099',
}

/** The colour of a commissioned type no pack describes. */
const UNDESCRIBED_TAG_COLOR = '#5c7cfa'

/** A wire value in words: `site_survey` reads "Site Survey". */
function typeInWords(type: string): string {
  return type
    .split('_')
    .filter(word => word.length > 0)
    .map(word => word.charAt(0).toUpperCase() + word.slice(1))
    .join(' ')
}

/**
 * How to draw *type*: as the pack that declares it describes it, in its own
 * words when no pack does, and as uncommissioned when there is no type.
 */
export function assetTagTypePresentation(
  type: AssetTagType | null | undefined
): AssetTagTypePresentation {
  if (type == null || type === '') return UNCOMMISSIONED_TAG_PRESENTATION
  return (
    registeredAssetTagTypes().get(type) ?? {
      label: typeInWords(type),
      color: UNDESCRIBED_TAG_COLOR,
    }
  )
}
