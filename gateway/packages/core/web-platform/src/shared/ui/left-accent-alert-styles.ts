// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/** Shared Alert styles: neutral background + 4px colored left border accent.
 *
 * Pass the return value as `styles` on a Mantine `Alert` with `variant="light"`.
 * Works in both light and dark mode via CSS `light-dark()`.
 */
export function leftAccentAlertStyles(color: string) {
  return {
    root: {
      '--_border-color': `light-dark(var(--mantine-color-${color}-6), var(--mantine-color-${color}-5))`,
      '--_title-color': `light-dark(var(--mantine-color-${color}-9), var(--mantine-color-${color}-3))`,
      border: '1px solid var(--mantine-color-default-border)',
      borderLeft: '4px solid var(--_border-color)',
      backgroundColor: `light-dark(var(--mantine-color-${color}-0), var(--mantine-color-dark-6))`,
      /* Links, on the background this actually draws rather than the saturated
       * banner the adaptive variant assumes — whose foreground is white, which
       * on the pale tint above lands at about 1.1:1. Blue in both modes, not
       * the alert's accent: a link inside a warning or an error still has to
       * read as a link, and the underline alone cannot carry that (ISA-101 /
       * WCAG 1.4.1). Consumed by the adaptive link rule in tokens.css. */
      '--ct-alert-link-color':
        'light-dark(var(--mantine-color-blue-9), var(--mantine-color-blue-4))',
      flexShrink: 0,
    },
    icon: {
      color: `light-dark(var(--mantine-color-${color}-7), var(--mantine-color-${color}-4))`,
    },
    message: {
      color:
        'light-dark(var(--mantine-color-black), var(--mantine-color-gray-1))',
    },
  }
}
