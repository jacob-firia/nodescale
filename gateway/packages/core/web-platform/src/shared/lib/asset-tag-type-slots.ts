// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Asset-tag-type slot mechanism — how the console draws the asset tag types a
 * pack declares (`WebPack.assetTagTypes`).
 *
 * The gateway learns its tag types from the product's packs and lists them at
 * `GET /asset-tags/types`; the console learns how to draw them the same way.
 * Every surface that shows a tag's type (the commissioning badge, the map's
 * markers, its legend) asks here, and a type no pack describes is drawn in a
 * neutral colour under its own words.
 *
 * Registration happens at app boot (`composeWebPack`), before any route can
 * render.
 */
import type { AssetTagTypePresentation } from '../../device-registry/contract'

const typesByPack = new Map<
  string,
  Readonly<Record<string, AssetTagTypePresentation>>
>()

/**
 * Register one pack's tag types.
 *
 * Keyed by pack id, so a pack composed twice replaces its own entry.
 */
export function registerAssetTagTypes(
  packId: string,
  types: Readonly<Record<string, AssetTagTypePresentation>>
): void {
  typesByPack.set(packId, types)
}

/**
 * Every registered tag type, packs in registration order and each pack's types
 * in its own order. A type two packs describe is listed once, as the later
 * pack describes it.
 */
export function registeredAssetTagTypes(): ReadonlyMap<
  string,
  AssetTagTypePresentation
> {
  const merged = new Map<string, AssetTagTypePresentation>()
  for (const types of typesByPack.values()) {
    for (const [type, presentation] of Object.entries(types)) {
      merged.set(type, presentation)
    }
  }
  return merged
}

/** Test seam — drops every registration. */
export function clearAssetTagTypes(): void {
  typesByPack.clear()
}
