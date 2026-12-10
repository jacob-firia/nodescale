// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { MantineColorsTuple } from '@mantine/core'

/**
 * Brand blue (#228BE6)
 * Primary color for buttons, links, and interactive elements
 */
export const brandBlue: MantineColorsTuple = [
  '#E7F5FF', // 0 - lightest (backgrounds, hover states)
  '#D0EBFF', // 1 - very light
  '#A5D8FF', // 2 - light
  '#74C0FC', // 3 - light-medium
  '#4DABF7', // 4 - medium-light
  '#228BE6', // 5 - BASE COLOR (brand)
  '#1C7ED6', // 6 - medium-dark (hover on primary buttons)
  '#1971C2', // 7 - dark
  '#1864AB', // 8 - very dark
  '#145591', // 9 - darkest
]

/**
 * "True Tungsten" Palette - Zero Blue Undertones
 * Strictly neutral greys (R=G=B) to eliminate any blue tint from dark mode.
 *
 * Layer Strategy:
 * - Layer 0 (The Chassis): Sidebar #050505 - deepest black, anchors the eye
 * - Layer 1 (The Surface): App background #0E0E0E - near-black, subtle lift from sidebar
 * - Layer 2 (The Panels): Cards #1F1F1F - true neutral grey, no blue
 *
 * Overrides default Mantine dark colors
 */
export const tungstenDark: MantineColorsTuple = [
  '#E5E5E5', // 0 - Main text (brightest)
  '#A3A3A3', // 1 - Secondary text
  '#737373', // 2 - Disabled / hints
  '#525252', // 3 - Borders (subtle)
  '#404040', // 4 - Strong borders
  '#262626', // 5 - UI elements (inputs)
  '#1F1F1F', // 6 - CARD BACKGROUND (True Neutral Grey - no blue)
  '#171717', // 7 - Hover states
  '#0E0E0E', // 8 - APP BACKGROUND (near-black, subtle lift from sidebar)
  '#050505', // 9 - SIDEBAR (Deep Black - anchors the eye)
]
