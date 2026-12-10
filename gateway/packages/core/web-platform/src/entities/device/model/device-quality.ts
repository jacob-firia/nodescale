// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Device freshness presentation (server-computed `quality`).
 *
 * The gateway decides the freshness tier (good | stale | bad) from its own clock
 * and ships it as `vm.quality`, so every operator sees the same tier regardless of
 * browser-clock skew. The FE renders it directly (ISA-101 "going gray") instead of
 * comparing timestamps client-side. This module owns ONLY the render palette
 * (color / label / muted) — never the tier decision, which is the backend's.
 */

/**
 * The freshness tier the gateway ships on every device view model.
 *
 * Declared here rather than projected off a kind's generated VM type (a kind
 * view model's `quality` field): the three tiers are a platform-wide
 * vocabulary every kind reports, so core naming one kind to borrow the union
 * would make this module depend on a product's schema for a fact that is not
 * the product's.
 */
export type DeviceQuality = 'good' | 'stale' | 'bad'

export interface QualityPresentation {
  /** Mantine color token. */
  readonly color: string
  /** Short operator label. */
  readonly label: string
  /** True when the surface should render a muted "last known" treatment. */
  readonly muted: boolean
}

/** ISA-101 going-gray: good = normal, stale = muted "last known", bad = offline (#6B7280). */
export const QUALITY_PRESENTATION: Record<DeviceQuality, QualityPresentation> =
  {
    good: { color: 'thermal-normal', label: 'Live', muted: false },
    stale: { color: 'thermal-caution', label: 'Last known', muted: true },
    bad: { color: 'thermal-offline', label: 'Offline', muted: true },
  }

export function qualityPresentation(
  quality: DeviceQuality
): QualityPresentation {
  return QUALITY_PRESENTATION[quality]
}
