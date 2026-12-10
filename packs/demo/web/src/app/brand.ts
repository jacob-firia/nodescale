// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { createIotTheme } from '@iot/ui/theme'
import { Mark, Wordmark } from './logo'

/**
 * The reference console's brand seam.
 *
 * The reference application's console runs the platform with no product pack, so it carries
 * the NodeScale name rather than a product's. This object is the additive `BrandConfig`:
 * `createIotTheme()` layers the brand's `primaryColor` + theme override between the shared base
 * and the app override.
 *
 * The logo is `./logo.tsx` (the wordmark the console draws in its rail, its slim header and the
 * sign-in screens, and the mark it draws in the collapsed rail); a new logo replaces that file
 * alone. The faces are Chakra Petch for display and IBM Plex Sans for body (both OFL,
 * self-hosted in `@iot/ui`'s `public/fonts/`, faces declared in `index.css`). The accent is the
 * shared theme's own `brand-blue`, the colour of a console that names no product. The console
 * opens in the light theme.
 */
export const demoBrand = {
  productId: 'demo',
  appName: 'NodeScale',
  wordmark: Wordmark,
  mark: Mark,
  primaryColor: 'brand-blue',
  theme: {
    // Device links, the filter button and a ready Identify draw in the accent.
    other: { accentColor: 'brand-blue' },
    fontFamily: "'IBM Plex Sans', system-ui, sans-serif",
    headings: { fontFamily: "'Chakra Petch', system-ui, sans-serif" },
  },
} as const

/** Demo Mantine theme = shared @iot/ui base + the brand layer. */
export const demoTheme = createIotTheme({}, demoBrand)
