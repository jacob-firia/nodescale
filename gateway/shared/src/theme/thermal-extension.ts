// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { MantineThemeOverride } from '@mantine/core'
import {
  thermalCritical,
  thermalWarning,
  thermalCaution,
  thermalNormal,
  thermalOffline,
} from './thermal-colors'

/**
 * Thermal palette — a theme extension.
 *
 * The temperature-alarm palette (critical/warning/caution/normal/offline) is
 * a temperature-monitoring concern, not a base design-system primitive. It is
 * packaged as a discrete `MantineThemeOverride` a product merges into its
 * theme, the same shape as the `WebPack.theme` extension seam.
 *
 * `createIotTheme` composes this extension by default, so every product
 * registers the `thermal-*` Mantine colors and the `theme.other.thermalColors`
 * aliases; the framework's battery and status displays read them.
 *
 * The semantic alarm/perf token layer in `tokens.css` deliberately does NOT
 * reference these Mantine color names — its `--ct-color-alarm-*` /
 * `--ct-color-perf-*` tokens carry their own values so the generic token
 * vocabulary resolves even when this extension is absent.
 *
 * Palette values are safety-critical (see `thermal-colors.ts`); the shared
 * `check:contrast` guard covers the WCAG pairs derived from them.
 */
export const thermalExtension: MantineThemeOverride = {
  colors: {
    'thermal-critical': thermalCritical,
    'thermal-warning': thermalWarning,
    'thermal-caution': thermalCaution,
    'thermal-normal': thermalNormal,
    'thermal-offline': thermalOffline,
  },
  other: {
    thermalColors: {
      critical: 'thermal-critical',
      warning: 'thermal-warning',
      caution: 'thermal-caution',
      normal: 'thermal-normal',
      offline: 'thermal-offline',
    },
  },
}
