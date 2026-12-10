// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Property-annotation slot mechanism — a sibling of `dashboard-tile-slots` and
 * `settings-section-slots`, for the device Properties tab.
 *
 * A device's NV properties are grouped into feature sets, and the tab that
 * renders them is generic: it reads a schema off the device and lays out
 * whatever it finds. A product can still have something extra to say about one
 * feature set — a pack can show extra status bits alongside `node`, sourced
 * from an endpoint only that pack's backend serves.
 *
 * Keeping only the registry here means the tab renders that annotation without
 * importing the pack, and — the part that is not merely stylistic — a no-pack
 * app does not poll an endpoint its backend has never heard of.
 *
 * Registration happens at app boot, before any device route can render.
 */
import type { ComponentType } from 'react'

const annotations = new Map<string, ComponentType>()

/**
 * Register a pack's annotations, keyed by the feature set each annotates.
 *
 * Takes the whole record rather than one entry at a time, like
 * `registerSseHandlers` and unlike the tile/section registries, because that is
 * the shape `WebPack` declares it in — so a composition root can hand the field
 * straight over with no loop and no per-entry typing.
 *
 * Idempotent by feature-set name: re-registering replaces the previous entry,
 * so a pack composed twice does not render its annotation twice.
 */
export function registerPropertyAnnotations(
  contributed: Readonly<Record<string, ComponentType>>
): void {
  for (const [featureSet, annotation] of Object.entries(contributed)) {
    annotations.set(featureSet, annotation)
  }
}

/** The registered annotation for a feature set, if any pack contributed one. */
export function getPropertyAnnotation(
  featureSet: string
): ComponentType | undefined {
  return annotations.get(featureSet)
}

/** Test seam — drops every registration. */
export function clearPropertyAnnotations(): void {
  annotations.clear()
}
