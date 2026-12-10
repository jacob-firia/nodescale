// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ComponentType } from 'react'
import type { MantineThemeOverride } from '@mantine/core'

/**
 * Brand seam for the shared design system.
 *
 * A `BrandConfig` is the single object a product supplies to swap the parts of
 * `@iot/ui` that carry a company/product identity — the primary color, the
 * wordmark, the app/product name — without forking the factory. It is
 * optional: `createIotTheme()` with no config renders the design system's own
 * base, which names no product, and each app passes its own brand.
 *
 * Evolution rule: this contract evolves **additively only** —
 * new fields are always optional, never breaking. The `ext` escape hatch lets a
 * product carry brand data the field set does not yet model without forcing a
 * contract change; a repeated `ext` key is the signal to promote it to a
 * first-class field.
 */

/** Size scale for a rendered wordmark. */
export type BrandWordmarkSize = 'sm' | 'md' | 'lg'

/** Props a wordmark component receives when the seam renders it. */
export interface BrandWordmarkComponentProps {
  readonly size?: BrandWordmarkSize
  readonly as?: 'h1' | 'div'
}

/** Props a mark component receives: its height in pixels. */
export interface BrandMarkProps {
  readonly size?: number
}

/**
 * Declarative wordmark: a plain-text brand name rendered in an optional display
 * font. Used when a product does not ship a bespoke wordmark component.
 */
export interface BrandWordmarkText {
  readonly text: string
  readonly fontFamily?: string
}

export interface BrandConfig {
  /** Stable machine identifier for the product (e.g. `'demo'`). */
  readonly productId: string
  /** Human-facing application name (e.g. `'Site Console'`). */
  readonly appName: string
  /**
   * Wordmark to render in brand chrome — either a bespoke component from the
   * product's own package or a declarative text spec for a simple wordmark.
   */
  readonly wordmark:
    | ComponentType<BrandWordmarkComponentProps>
    | BrandWordmarkText
  /**
   * The brand's mark alone, for a space too narrow for the wordmark (a
   * collapsed rail). `size` is its height in pixels.
   */
  readonly mark?: ComponentType<BrandMarkProps>
  /** Mantine primary color key (must resolve in the theme's `colors`). */
  readonly primaryColor: string
  /**
   * Optional Mantine theme override layered over the shared base and beneath
   * the app-level override — the escape hatch for brand-specific theming that
   * does not fit the explicit fields above.
   */
  readonly theme?: MantineThemeOverride
  /**
   * Per-product escape hatch. Carries brand data not yet modeled
   * by a first-class field; provisional, subject to promotion on repeat use.
   */
  readonly ext?: Record<string, unknown>
}

/** True when a `BrandConfig.wordmark` is the declarative text spec. */
export function isBrandWordmarkText(
  wordmark: BrandConfig['wordmark']
): wordmark is BrandWordmarkText {
  return typeof wordmark === 'object' && wordmark !== null && 'text' in wordmark
}
